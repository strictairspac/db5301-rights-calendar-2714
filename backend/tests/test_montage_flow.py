"""Integration tests for montage cut approval and idempotent release.

These use a real PostgreSQL database (the same one the app talks to).  They are
skipped when the database is unreachable so the pure-domain tests still run in
lightweight environments.
"""

import uuid

import pytest
from sqlalchemy import text

from src.config.settings import engine
from src.services import montage, montage_store


def _database_ready():
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(not _database_ready(), reason="PostgreSQL is not reachable")


def _programme(tag):
    payload = montage.SPEC["sample"]
    payload = {**payload, "title": f"测试串映-{tag}"}
    return montage_store.create_programme(payload, "tester")


def test_release_requires_approval_and_is_idempotent():
    programme = _programme(uuid.uuid4().hex[:6])
    cut = programme["cuts"][0]
    assert cut["evaluation"]["status"] == "ready"

    with pytest.raises(Exception) as error:
        montage_store.release_cut(cut["id"], None, "tester")
    assert getattr(error.value, "status_code", None) == 409

    montage_store.approve_cut(cut["id"], "逐分钟核对通过", "reviewer")
    first = montage_store.release_cut(cut["id"], "key-" + uuid.uuid4().hex, "tester")
    retry = montage_store.release_cut(cut["id"], None, "tester")
    assert retry["receipt"] == first["receipt"]
    assert retry["cut_version"] == first["cut_version"]


def test_new_cut_needs_its_own_approval_while_old_cut_stays():
    programme = _programme(uuid.uuid4().hex[:6])
    first = programme["cuts"][0]
    montage_store.approve_cut(first["id"], "首版通过", "reviewer")
    receipt = montage_store.release_cut(first["id"], None, "tester")["receipt"]

    segments = [dict(row) for row in first["segments"]]
    segments[1] = {**segments[1], "source_start_minute": 2, "source_end_minute": 8,
                   "broadcast_starts_at": "2026-12-04T19:00+08:00",
                   "broadcast_ends_at": "2026-12-04T19:06+08:00"}
    segments[2] = {**segments[2], "broadcast_starts_at": "2026-12-04T19:06+08:00",
                   "broadcast_ends_at": "2026-12-04T19:16+08:00"}
    segments[3] = {**segments[3], "broadcast_starts_at": "2026-12-04T19:16+08:00",
                   "broadcast_ends_at": "2026-12-04T19:26+08:00"}
    segments[4] = {**segments[4], "broadcast_starts_at": "2026-12-04T19:26+08:00",
                   "broadcast_ends_at": "2026-12-04T19:36+08:00"}
    added = montage_store.add_cut(programme["id"], segments, "tester")
    assert added["created"] is True
    new_cut = added["cut"]
    assert new_cut["version"] == first["version"] + 1
    assert new_cut["approval"] is None

    # The old, already approved cut still resolves to its original receipt.
    assert montage_store.release_cut(first["id"], None, "tester")["receipt"] == receipt

    with pytest.raises(Exception) as error:
        montage_store.release_cut(new_cut["id"], None, "tester")
    assert getattr(error.value, "status_code", None) == 409


def test_supplemental_rights_unblock_a_cut_without_reapproval():
    programme = _programme(uuid.uuid4().hex[:6])
    added = montage_store.add_cut(programme["id"], montage.SPEC["variant"]["segments"], "tester")
    blocked = added["cut"]
    assert blocked["evaluation"]["status"] == "blocked"
    montage_store.approve_cut(blocked["id"], "先核准版本", "reviewer")

    with pytest.raises(Exception) as error:
        montage_store.release_cut(blocked["id"], None, "tester")
    assert getattr(error.value, "status_code", None) == 409

    montage_store.add_rights(programme["id"], [
        dict(right_id="SUP-1", film_id="F-06", territory="上海", medium="影院",
             starts_at="2026-12-04T19:43+08:00", ends_at="2026-12-04T19:48+08:00",
             source_start_minute=5, source_end_minute=10),
        dict(right_id="SUP-2", film_id="F-07", territory="上海", medium="影院",
             starts_at="2026-12-04T19:48+08:00", ends_at="2026-12-04T19:53+08:00",
             source_start_minute=0, source_end_minute=5),
    ], "tester")
    released = montage_store.release_cut(blocked["id"], None, "tester")
    assert released["cut_version"] == blocked["version"]


def test_row_reorder_is_the_same_cut():
    programme = _programme(uuid.uuid4().hex[:6])
    first = programme["cuts"][0]
    again = montage_store.add_cut(programme["id"], list(reversed(first["segments"])), "tester")
    assert again["created"] is False
    assert again["cut"]["version"] == first["version"]


def test_duplicate_right_identifiers_are_rejected():
    programme = _programme(uuid.uuid4().hex[:6])
    with pytest.raises(Exception) as error:
        montage_store.add_rights(programme["id"], [programme["rights"][0]], "tester")
    assert getattr(error.value, "status_code", None) == 409
