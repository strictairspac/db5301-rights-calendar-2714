"""Database workflow for opening montages, cut versions and releases."""

import uuid

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from src.config.settings import engine
from src.models.tables import (audit, montage_approvals, montage_cuts,
                               montage_programmes, montage_releases)
from src.services import montage
from src.utils.time import utc_time


def spec():
    return montage.SPEC


def _log(conn, actor, action, reference):
    conn.execute(audit.insert().values(actor=actor, action=action, reference=str(reference),
                                       created_at=utc_time()))


def _programme_row(row):
    return {key: row[key] for key in
            ('id', 'slug', 'title', 'territory', 'medium', 'rights', 'author', 'created_at')}


def _cut_row(row):
    return {key: row[key] for key in
            ('id', 'programme_id', 'version', 'segments', 'digest', 'author', 'created_at')}


def _approval_row(row):
    return {key: row[key] for key in ('id', 'cut_id', 'actor', 'note', 'basis', 'created_at')}


def _release_row(row):
    return {key: row[key] for key in
            ('id', 'cut_id', 'programme_id', 'receipt', 'status', 'basis', 'idempotency_key',
             'actor', 'created_at')}


def _evaluate(programme, cut):
    return montage.evaluate(cut['segments'], programme['rights'], programme)


def _cut_detail(programme, cut, approval, release):
    evaluation = _evaluate(programme, cut)
    return {
        **_cut_row(cut),
        'evaluation': evaluation,
        'approval': _approval_row(approval) if approval else None,
        'release': _release_row(release) if release else None,
        'publishable': bool(approval) and evaluation['status'] == 'ready' and release is None,
    }


def _programme_detail(conn, programme, include_minutes=True):
    cuts = conn.execute(select(montage_cuts).where(montage_cuts.c.programme_id == programme['id'])
                        .order_by(montage_cuts.c.version)).mappings().all()
    approvals = {row['cut_id']: row for row in conn.execute(
        select(montage_approvals).where(montage_approvals.c.cut_id.in_(
            [cut['id'] for cut in cuts] or [-1]))).mappings()}
    releases = {row['cut_id']: row for row in conn.execute(
        select(montage_releases).where(montage_releases.c.cut_id.in_(
            [cut['id'] for cut in cuts] or [-1]))).mappings()}
    detail = {**_programme_row(programme), 'cuts': []}
    for cut in cuts:
        entry = _cut_detail(programme, cut, approvals.get(cut['id']), releases.get(cut['id']))
        if not include_minutes:
            entry['evaluation'] = {key: value for key, value in entry['evaluation'].items()
                                   if key != 'sections'}
            for segment in entry['evaluation']['segments']:
                segment.pop('minutes', None)
        detail['cuts'].append(entry)
    latest = detail['cuts'][-1] if detail['cuts'] else None
    detail['blocked_segment_ids'] = latest['evaluation']['blocking_segment_ids'] if latest else []
    detail['status'] = latest['evaluation']['status'] if latest else 'empty'
    detail['latest_cut_id'] = latest['id'] if latest else None
    return detail


def _find_programme(conn, programme_id, lock=False):
    statement = select(montage_programmes).where(montage_programmes.c.id == programme_id)
    if lock:
        statement = statement.with_for_update()
    row = conn.execute(statement).mappings().first()
    if row is None:
        raise HTTPException(404, '找不到该串映节目')
    return row


def _find_cut(conn, cut_id, lock=False):
    statement = select(montage_cuts).where(montage_cuts.c.id == cut_id)
    if lock:
        statement = statement.with_for_update()
    row = conn.execute(statement).mappings().first()
    if row is None:
        raise HTTPException(404, '找不到该剪辑版本')
    return row


def _parse(parser, value):
    try:
        return parser(value)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


def create_programme(payload, actor):
    if not isinstance(payload, dict):
        raise HTTPException(422, '串映输入须为对象')
    programme = _parse(montage.parse_programme, payload)
    rights = _parse(montage.parse_rights, payload.get('rights'))
    segments = None
    if payload.get('segments') is not None:
        segments = _parse(montage.parse_segments, payload.get('segments'))
    try:
        with engine.begin() as conn:
            programme_id = conn.execute(montage_programmes.insert().values(
                slug=uuid.uuid4().hex, **programme, rights=rights, author=actor,
                created_at=utc_time())).inserted_primary_key[0]
            _log(conn, actor, 'montage_programme', programme_id)
            if segments is not None:
                digest = montage.segment_digest(segments)
                cut_id = conn.execute(montage_cuts.insert().values(
                    programme_id=programme_id, version=1, segments=segments, digest=digest,
                    author=actor, created_at=utc_time())).inserted_primary_key[0]
                _log(conn, actor, 'montage_cut', cut_id)
            return _programme_detail(conn, _find_programme(conn, programme_id))
    except IntegrityError:
        raise HTTPException(409, '串映节目登记冲突，请重试') from None


def list_programmes():
    with engine.connect() as conn:
        rows = conn.execute(select(montage_programmes)
                            .order_by(montage_programmes.c.id.desc()).limit(100)).mappings().all()
        return [_programme_detail(conn, row, include_minutes=False) for row in rows]


def get_programme(programme_id):
    with engine.connect() as conn:
        return _programme_detail(conn, _find_programme(conn, programme_id))


def add_cut(programme_id, segments_payload, actor):
    segments = _parse(montage.parse_segments, segments_payload)
    digest = montage.segment_digest(segments)
    try:
        with engine.begin() as conn:
            programme = _find_programme(conn, programme_id, lock=True)
            existing = conn.execute(select(montage_cuts).where(
                montage_cuts.c.programme_id == programme_id,
                montage_cuts.c.digest == digest)).mappings().first()
            if existing is not None:
                # Re-registering the exact same cut returns the original version.
                approval = conn.execute(select(montage_approvals).where(
                    montage_approvals.c.cut_id == existing['id'])).mappings().first()
                release = conn.execute(select(montage_releases).where(
                    montage_releases.c.cut_id == existing['id'])).mappings().first()
                return {'created': False,
                        'cut': _cut_detail(programme, existing, approval, release)}
            version = conn.execute(select(func.coalesce(func.max(montage_cuts.c.version), 0)).where(
                montage_cuts.c.programme_id == programme_id)).scalar_one() + 1
            cut_id = conn.execute(montage_cuts.insert().values(
                programme_id=programme_id, version=version, segments=segments, digest=digest,
                author=actor, created_at=utc_time())).inserted_primary_key[0]
            _log(conn, actor, 'montage_cut', cut_id)
            return {'created': True, 'cut': _cut_detail(programme, _find_cut(conn, cut_id), None, None)}
    except IntegrityError:
        raise HTTPException(409, '剪辑版本登记冲突，请重试') from None


def approve_cut(cut_id, note, actor):
    note = note.strip()
    if not note:
        raise HTTPException(422, '核准意见不能为空')
    try:
        with engine.begin() as conn:
            cut = _find_cut(conn, cut_id, lock=True)
            programme = _find_programme(conn, cut['programme_id'])
            existing = conn.execute(select(montage_approvals).where(
                montage_approvals.c.cut_id == cut_id)).mappings().first()
            if existing is not None:
                return _approval_row(existing)
            evaluation = _evaluate(programme, cut)
            approval_id = conn.execute(montage_approvals.insert().values(
                cut_id=cut_id, actor=actor, note=note, basis=montage.basis(evaluation),
                created_at=utc_time())).inserted_primary_key[0]
            _log(conn, actor, 'montage_approve', approval_id)
            return _approval_row(conn.execute(select(montage_approvals).where(
                montage_approvals.c.id == approval_id)).mappings().one())
    except IntegrityError:
        with engine.connect() as conn:
            existing = conn.execute(select(montage_approvals).where(
                montage_approvals.c.cut_id == cut_id)).mappings().first()
            if existing is not None:
                return _approval_row(existing)
        raise HTTPException(409, '核准登记冲突，请重试') from None


def add_rights(programme_id, rights_payload, actor):
    """Append supplemental grants; existing grants stay untouched."""
    rights = _parse(montage.parse_rights, rights_payload)
    try:
        with engine.begin() as conn:
            programme = _find_programme(conn, programme_id, lock=True)
            known = {grant['right_id'] for grant in programme['rights']}
            clashes = sorted({grant['right_id'] for grant in rights} & known)
            if clashes:
                raise HTTPException(409, f"授权编号已存在：{'、'.join(clashes)}")
            merged = [*programme['rights'], *rights]
            conn.execute(montage_programmes.update().where(
                montage_programmes.c.id == programme_id).values(rights=merged))
            _log(conn, actor, 'montage_rights', programme_id)
            return _programme_detail(conn, _find_programme(conn, programme_id))
    except IntegrityError:
        raise HTTPException(409, '授权登记冲突，请重试') from None


def _release_detail(conn, release):
    cut = conn.execute(select(montage_cuts).where(montage_cuts.c.id == release['cut_id'])).mappings().one()
    programme = conn.execute(select(montage_programmes).where(
        montage_programmes.c.id == release['programme_id'])).mappings().one()
    return {
        **_release_row(release),
        'programme_title': programme['title'],
        'territory': programme['territory'],
        'medium': programme['medium'],
        'cut_version': cut['version'],
        'cut_digest': cut['digest'],
    }


def release_cut(cut_id, idempotency_key, actor):
    if idempotency_key is not None:
        idempotency_key = idempotency_key.strip()
        if not idempotency_key or len(idempotency_key) > 80:
            raise HTTPException(422, '幂等键须为 1 至 80 个字符')
    try:
        with engine.begin() as conn:
            cut = _find_cut(conn, cut_id, lock=True)
            programme = _find_programme(conn, cut['programme_id'])
            existing = conn.execute(select(montage_releases).where(
                montage_releases.c.cut_id == cut_id)).mappings().first()
            if existing is not None:
                # A retry still resolves to the original cut and its receipt.
                return _release_detail(conn, existing)
            if idempotency_key is not None:
                claimed = conn.execute(select(montage_releases).where(
                    montage_releases.c.idempotency_key == idempotency_key)).mappings().first()
                if claimed is not None:
                    if claimed['cut_id'] != cut_id:
                        raise HTTPException(409, '该幂等键已用于其他剪辑')
                    return _release_detail(conn, claimed)
            approval = conn.execute(select(montage_approvals).where(
                montage_approvals.c.cut_id == cut_id)).mappings().first()
            if approval is None:
                raise HTTPException(409, '剪辑尚未核准，不能发布')
            evaluation = _evaluate(programme, cut)
            if evaluation['status'] != 'ready':
                blocked = '、'.join(evaluation['blocking_segment_ids']) or '—'
                raise HTTPException(
                    409, f"剪辑仍有 {evaluation['metrics']['卡住分钟']} 分钟未授权，卡住片段：{blocked}")
            basis = {
                'programme': {'title': programme['title'], 'territory': programme['territory'],
                              'medium': programme['medium']},
                'cut': {'version': cut['version'], 'digest': cut['digest']},
                'metrics': evaluation['metrics'],
                'segments': montage.basis(evaluation),
            }
            release_id = conn.execute(montage_releases.insert().values(
                cut_id=cut_id, programme_id=programme['id'], receipt=uuid.uuid4().hex,
                status='已发布', basis=basis, idempotency_key=idempotency_key, actor=actor,
                created_at=utc_time())).inserted_primary_key[0]
            _log(conn, actor, 'montage_release', release_id)
            return _release_detail(conn, conn.execute(select(montage_releases).where(
                montage_releases.c.id == release_id)).mappings().one())
    except IntegrityError:
        with engine.connect() as conn:
            existing = conn.execute(select(montage_releases).where(
                montage_releases.c.cut_id == cut_id)).mappings().first()
            if existing is not None:
                return _release_detail(conn, existing)
            if idempotency_key is not None:
                claimed = conn.execute(select(montage_releases).where(
                    montage_releases.c.idempotency_key == idempotency_key)).mappings().first()
                if claimed is not None:
                    raise HTTPException(409, '该幂等键已用于其他剪辑') from None
        raise HTTPException(409, '发布登记冲突，请重试') from None


def list_releases():
    with engine.connect() as conn:
        rows = conn.execute(select(montage_releases)
                            .order_by(montage_releases.c.id.desc()).limit(100)).mappings().all()
        return [_release_detail(conn, row) for row in rows]


def get_release(release_id):
    with engine.connect() as conn:
        row = conn.execute(select(montage_releases).where(
            montage_releases.c.id == release_id)).mappings().first()
        if row is None:
            raise HTTPException(404, '找不到该发布回执')
        return _release_detail(conn, row)


def get_cut(cut_id):
    with engine.connect() as conn:
        cut = _find_cut(conn, cut_id)
        programme = _find_programme(conn, cut['programme_id'])
        approval = conn.execute(select(montage_approvals).where(
            montage_approvals.c.cut_id == cut_id)).mappings().first()
        release = conn.execute(select(montage_releases).where(
            montage_releases.c.cut_id == cut_id)).mappings().first()
        return _cut_detail(programme, cut, approval, release)


def overview():
    return {'programmes': list_programmes(), 'releases': list_releases()}
