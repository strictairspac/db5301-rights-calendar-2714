"""HTTP-level tests for the montage endpoints and role boundaries."""

import uuid

import pytest
from sqlalchemy import text

from src.config.settings import engine
from src.services import montage


def _database_ready():
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(not _database_ready(), reason="PostgreSQL is not reachable")


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient

    from src.main import app

    with TestClient(app) as test_client:
        yield test_client


def _token(client, username):
    response = client.post("/login", json={"username": username,
                                           "password": "Demo-Walkthrough-2026"})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['token']}"}


def test_role_boundaries(client):
    operator = _token(client, "operator")
    reviewer = _token(client, "reviewer")
    viewer = _token(client, "viewer")
    payload = {**montage.SPEC["sample"], "title": "接口角色-" + uuid.uuid4().hex[:6]}
    assert client.post("/montages", json={"payload": payload}, headers=viewer).status_code == 403
    created = client.post("/montages", json={"payload": payload}, headers=operator).json()
    cut = created["cuts"][0]
    assert client.post(f"/montages/cuts/{cut['id']}/approval", json={"note": "x"},
                       headers=operator).status_code == 403
    assert client.post(f"/montages/cuts/{cut['id']}/approval", json={"note": "x"},
                       headers=reviewer).status_code == 200
    # Reviewer may not publish; operator may not approve.
    assert client.post(f"/montages/cuts/{cut['id']}/release", json={},
                       headers=reviewer).status_code == 403


def test_release_is_idempotent_over_http(client):
    operator = _token(client, "operator")
    reviewer = _token(client, "reviewer")
    payload = {**montage.SPEC["sample"], "title": "接口幂等-" + uuid.uuid4().hex[:6]}
    programme = client.post("/montages", json={"payload": payload}, headers=operator).json()
    cut = programme["cuts"][0]
    assert client.post(f"/montages/cuts/{cut['id']}/release", json={},
                       headers=operator).status_code == 409
    client.post(f"/montages/cuts/{cut['id']}/approval", json={"note": "通过"}, headers=reviewer)
    first = client.post(f"/montages/cuts/{cut['id']}/release", json={}, headers=operator).json()
    retry = client.post(f"/montages/cuts/{cut['id']}/release", json={}, headers=operator).json()
    assert first["receipt"] == retry["receipt"]
    assert first["cut_version"] == retry["cut_version"]
    assert first["basis"]["segments"]


def test_validation_error_is_422(client):
    operator = _token(client, "operator")
    payload = {**montage.SPEC["sample"], "title": "接口校验-" + uuid.uuid4().hex[:6],
               "segments": [{**montage.SPEC["sample"]["segments"][0],
                             "broadcast_ends_at": "2026-12-04T18:55+08:00"}]}
    response = client.post("/montages", json={"payload": payload}, headers=operator)
    assert response.status_code == 422
    assert "播出时长" in response.json()["detail"]
