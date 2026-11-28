import uuid

from sqlalchemy import func, select
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.dialects.postgresql import insert as postgres_insert

from src.config.settings import IS_MYSQL, engine
from src.constants.workflow import Role
from src.models.tables import (audit, cases, evidence, montage_approvals,
                               montage_cuts, montage_programmes, runs, schema, users)
from src.services import montage
from src.services.domain import SPEC
from src.services.security import hash_password
from src.utils.time import utc_time


def keep_existing(conn, table, key, values):
    if IS_MYSQL:
        statement = mysql_insert(table).values(**values).on_duplicate_key_update(id=table.c.id)
    else:
        statement = postgres_insert(table).values(**values).on_conflict_do_nothing(index_elements=[key])
    conn.execute(statement)


def seed_montage(conn):
    payload = montage.SPEC['sample']
    programme = montage.parse_programme(payload)
    rights = montage.parse_rights(payload['rights'])
    segments = montage.parse_segments(payload['segments'])
    existing = conn.execute(select(montage_programmes).where(
        montage_programmes.c.title == programme['title'])).mappings().first()
    if existing is not None:
        return existing['id']
    programme_id = conn.execute(montage_programmes.insert().values(
        slug=uuid.uuid4().hex, **programme, rights=rights, author='demo',
        created_at=utc_time())).inserted_primary_key[0]
    cut_id = conn.execute(montage_cuts.insert().values(
        programme_id=programme_id, version=1, segments=segments,
        digest=montage.segment_digest(segments), author='demo',
        created_at=utc_time())).inserted_primary_key[0]
    evaluation = montage.evaluate(segments, rights, programme)
    conn.execute(montage_approvals.insert().values(
        cut_id=cut_id, actor='reviewer', note='开幕串映首版核对通过，按逐分钟授权映射核准。',
        basis=montage.basis(evaluation), created_at=utc_time()))
    return programme_id


def seed():
    with engine.begin() as conn:
        for role in Role:
            keep_existing(conn, users, 'username', {'username': role.value, 'role': role.value,
                'password_hash': hash_password('Demo-Walkthrough-2026')})
        keep_existing(conn, cases, 'slug', {'slug': 'demo', 'title': SPEC['name'],
            'payload': SPEC['sample'], 'author': 'demo', 'created_at': utc_time()})
        seed_montage(conn)
        return {table.name: conn.execute(select(func.count()).select_from(table)).scalar_one()
                for table in (users, cases, runs, evidence, audit, montage_programmes,
                              montage_cuts, montage_approvals)}


if __name__ == '__main__':
    schema.create_all(engine)
    print(seed())
