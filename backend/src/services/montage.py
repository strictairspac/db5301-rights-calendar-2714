"""Opening montage: per-minute rights checks for spliced programmes.

A montage airs clips taken from several source films.  Every broadcast minute
maps to one original-film minute.  For that minute to be licensed, the
broadcast instant *and* the mapped source minute must be covered by one and
the same grant.  Different minutes of a clip may rely on different grants, but
a single minute may not borrow its broadcast time from one grant and its
content range from another.

This module is database free: inputs are validated and evaluated in memory so
the same rules back the HTTP API, the demo seed and the tests.
"""

from collections import Counter
from datetime import timedelta
from hashlib import sha256

from src.utils.encoding import canonical
from src.utils.timestamps import desk_time, parse_time

SPEC = {
    "name": "开幕串映·片段授权",
    "summary": "把多部影片的片段接成一场，逐播出分钟核对原片分钟与播出时刻是否落在同一份串映授权内。",
    "customer": "潮幕影展开幕式排片组与版权组",
    "entity_labels": ["开幕串映", "串映片段", "剪辑版本", "发布回执"],
    "field_labels": {},
    "guidance": (
        "片段登记原片入点分钟与播出起止时刻，播出时长须与原片分钟数一致。"
        "逐播出分钟核对：该分钟对应的原片分钟和播出时刻必须同时落入同一份串映授权；"
        "同一片段重复播出时按各自播出时刻分别核对。剪辑以版本登记，已核准版本保持可发，"
        "新版本须单独核准。发布按版本幂等，未收到回执时用同一版本重试会返回原回执。"
    ),
    "sample": {
        "title": "开幕串映《潮汐之间》",
        "territory": "上海",
        "medium": "影院",
        "segments": [
            dict(segment_id="S-01", film_id="F-01", source_start_minute=0, source_end_minute=10,
                 broadcast_starts_at="2026-12-04T18:50+08:00", broadcast_ends_at="2026-12-04T19:00+08:00"),
            dict(segment_id="S-02", film_id="F-02", source_start_minute=0, source_end_minute=8,
                 broadcast_starts_at="2026-12-04T19:00+08:00", broadcast_ends_at="2026-12-04T19:08+08:00"),
            dict(segment_id="S-03", film_id="F-01", source_start_minute=0, source_end_minute=10,
                 broadcast_starts_at="2026-12-04T19:08+08:00", broadcast_ends_at="2026-12-04T19:18+08:00"),
            dict(segment_id="S-04", film_id="F-03", source_start_minute=12, source_end_minute=22,
                 broadcast_starts_at="2026-12-04T19:18+08:00", broadcast_ends_at="2026-12-04T19:28+08:00"),
            dict(segment_id="S-05", film_id="F-04", source_start_minute=10, source_end_minute=20,
                 broadcast_starts_at="2026-12-04T19:28+08:00", broadcast_ends_at="2026-12-04T19:38+08:00"),
        ],
        "rights": [
            dict(right_id="R-M1", film_id="F-01", territory="上海", medium="影院",
                 starts_at="2026-12-04T18:45+08:00", ends_at="2026-12-04T19:12+08:00",
                 source_start_minute=0, source_end_minute=12),
            dict(right_id="R-M2", film_id="F-02", territory="上海", medium="影院",
                 starts_at="2026-12-04T18:55+08:00", ends_at="2026-12-04T19:10+08:00",
                 source_start_minute=0, source_end_minute=10),
            dict(right_id="R-M3", film_id="F-01", territory="上海", medium="影院",
                 starts_at="2026-12-04T19:12+08:00", ends_at="2026-12-04T19:30+08:00",
                 source_start_minute=0, source_end_minute=20),
            dict(right_id="R-M4", film_id="F-03", territory="上海", medium="影院",
                 starts_at="2026-12-04T19:15+08:00", ends_at="2026-12-04T19:30+08:00",
                 source_start_minute=0, source_end_minute=30),
            dict(right_id="R-M5", film_id="F-04", territory="上海", medium="影院",
                 starts_at="2026-12-04T19:28+08:00", ends_at="2026-12-04T19:38+08:00",
                 source_start_minute=10, source_end_minute=20),
            dict(right_id="R-M6", film_id="F-06", territory="上海", medium="影院",
                 starts_at="2026-12-04T19:38+08:00", ends_at="2026-12-04T19:48+08:00",
                 source_start_minute=0, source_end_minute=5),
            dict(right_id="R-M7", film_id="F-06", territory="上海", medium="影院",
                 starts_at="2026-12-04T19:50+08:00", ends_at="2026-12-04T20:00+08:00",
                 source_start_minute=5, source_end_minute=10),
        ],
    },
    "variant": {
        "title": "开幕串映《潮汐之间·备选剪辑》",
        "segments": [
            dict(segment_id="S-01", film_id="F-01", source_start_minute=0, source_end_minute=10,
                 broadcast_starts_at="2026-12-04T18:50+08:00", broadcast_ends_at="2026-12-04T19:00+08:00"),
            dict(segment_id="S-02", film_id="F-02", source_start_minute=0, source_end_minute=8,
                 broadcast_starts_at="2026-12-04T19:00+08:00", broadcast_ends_at="2026-12-04T19:08+08:00"),
            dict(segment_id="S-03", film_id="F-01", source_start_minute=0, source_end_minute=10,
                 broadcast_starts_at="2026-12-04T19:08+08:00", broadcast_ends_at="2026-12-04T19:18+08:00"),
            dict(segment_id="S-04", film_id="F-03", source_start_minute=12, source_end_minute=22,
                 broadcast_starts_at="2026-12-04T19:18+08:00", broadcast_ends_at="2026-12-04T19:28+08:00"),
            dict(segment_id="S-05", film_id="F-04", source_start_minute=10, source_end_minute=20,
                 broadcast_starts_at="2026-12-04T19:28+08:00", broadcast_ends_at="2026-12-04T19:38+08:00"),
            dict(segment_id="S-06", film_id="F-06", source_start_minute=0, source_end_minute=10,
                 broadcast_starts_at="2026-12-04T19:38+08:00", broadcast_ends_at="2026-12-04T19:48+08:00"),
            dict(segment_id="S-07", film_id="F-07", source_start_minute=0, source_end_minute=5,
                 broadcast_starts_at="2026-12-04T19:48+08:00", broadcast_ends_at="2026-12-04T19:53+08:00"),
        ],
    },
}

LABELS = {
    "title": "节目名称",
    "territory": "地域",
    "medium": "媒介",
    "segments": "串映片段",
    "rights": "串映授权窗口",
    "segment_id": "片段编号",
    "right_id": "授权编号",
    "film_id": "影片编号",
    "source_start_minute": "原片入点分钟",
    "source_end_minute": "原片出点分钟",
    "broadcast_starts_at": "播出开始时间",
    "broadcast_ends_at": "播出结束时间",
    "starts_at": "授权开始时间",
    "ends_at": "授权结束时间",
}

SEGMENT_FIELDS = ("segment_id", "film_id", "source_start_minute", "source_end_minute",
                  "broadcast_starts_at", "broadcast_ends_at")
SPEC["field_labels"] = LABELS


def _text(record, field, label, limit=None, concrete=False):
    value = record.get(field)
    if not isinstance(value, str) or not value.strip() or "\x00" in value:
        raise ValueError(f"{label}的{LABELS[field]}须为有效非空文本")
    value = value.strip()
    if limit is not None and len(value) > limit:
        raise ValueError(f"{label}的{LABELS[field]}超过 {limit} 个字符")
    if concrete and "*" in value:
        raise ValueError(f"{label}须填写具体的地域和媒介")
    return value


def _minute(record, field, label):
    value = record.get(field)
    if type(value) is not int or value < 0:
        raise ValueError(f"{label}的{LABELS[field]}须为非负整数")
    return value


def _time(record, field, label):
    return parse_time(record.get(field), f"{label}{LABELS[field]}")


def _window(start, end, label):
    if end <= start:
        raise ValueError(f"{label}的结束时间须晚于开始时间")
    return start, end


def parse_programme(record):
    """Validate programme metadata shared by every cut version."""
    if not isinstance(record, dict):
        raise ValueError("串映节目须为对象")
    return {
        "title": _text(record, "title", "串映节目", 120),
        "territory": _text(record, "territory", "串映节目", 40, concrete=True),
        "medium": _text(record, "medium", "串映节目", 40, concrete=True),
    }


def parse_segments(records):
    """Validate and normalise an ordered cut into a list of segment rows."""
    if not isinstance(records, list):
        raise ValueError("串映片段须为列表")
    if not records:
        raise ValueError("串映片段须至少包含一个片段")
    rows = []
    identifiers = set()
    for number, record in enumerate(records, start=1):
        label = f"串映片段第 {number} 行"
        if not isinstance(record, dict):
            raise ValueError(f"{label}须为对象")
        segment_id = _text(record, "segment_id", label, 40)
        if segment_id in identifiers:
            raise ValueError(f"{label}的{LABELS['segment_id']}重复（{segment_id}）")
        identifiers.add(segment_id)
        source_start = _minute(record, "source_start_minute", label)
        source_end = _minute(record, "source_end_minute", label)
        if source_end <= source_start:
            raise ValueError(f"{label}的原片出点分钟须晚于原片入点分钟")
        start, end = _window(_time(record, "broadcast_starts_at", label),
                             _time(record, "broadcast_ends_at", label), label)
        broadcast_minutes = int((end - start).total_seconds() // 60)
        if broadcast_minutes != source_end - source_start:
            raise ValueError(f"{label}的播出时长须与原片分钟数一致")
        rows.append({
            "segment_id": segment_id,
            "film_id": _text(record, "film_id", label, 40),
            "source_start_minute": source_start,
            "source_end_minute": source_end,
            "broadcast_starts_at": desk_time(start),
            "broadcast_ends_at": desk_time(end),
        })
    rows.sort(key=lambda row: (parse_time(row["broadcast_starts_at"], ""), row["segment_id"]))
    for previous, current in zip(rows, rows[1:]):
        if parse_time(current["broadcast_starts_at"], "") < parse_time(previous["broadcast_ends_at"], ""):
            raise ValueError(
                f"片段 {previous['segment_id']} 与 {current['segment_id']} 的播出时段重叠"
            )
    return rows


def parse_rights(records):
    """Validate and normalise the montage grant ledger."""
    if not isinstance(records, list):
        raise ValueError("串映授权窗口须为列表")
    rows = []
    identifiers = set()
    for number, record in enumerate(records, start=1):
        label = f"串映授权第 {number} 行"
        if not isinstance(record, dict):
            raise ValueError(f"{label}须为对象")
        right_id = _text(record, "right_id", label, 40)
        if right_id in identifiers:
            raise ValueError(f"{label}的{LABELS['right_id']}重复（{right_id}）")
        identifiers.add(right_id)
        source_start = _minute(record, "source_start_minute", label)
        source_end = _minute(record, "source_end_minute", label)
        if source_end <= source_start:
            raise ValueError(f"{label}的授权原片出点分钟须晚于入点分钟")
        start, end = _window(_time(record, "starts_at", label), _time(record, "ends_at", label), label)
        rows.append({
            "right_id": right_id,
            "film_id": _text(record, "film_id", label, 40),
            "territory": _text(record, "territory", label, 40),
            "medium": _text(record, "medium", label, 40),
            "starts_at": desk_time(start),
            "ends_at": desk_time(end),
            "source_start_minute": source_start,
            "source_end_minute": source_end,
        })
    return rows


def segment_digest(segments):
    """Canonical fingerprint of a cut, independent of row order."""
    normalized = sorted(
        ({field: row[field] for field in SEGMENT_FIELDS} for row in segments),
        key=lambda row: (row["broadcast_starts_at"], row["segment_id"]),
    )
    return sha256(canonical(normalized)).hexdigest()


def _scope_matches(grant, scope):
    return (grant["territory"] in (scope["territory"], "*")
            and grant["medium"] in (scope["medium"], "*"))


def _reason(matching, broadcast_only, content_only):
    if not matching:
        return "无同影片、地域和媒介的串映授权"
    if not broadcast_only and not content_only:
        return "播出时刻与原片分钟均未授权"
    if not broadcast_only:
        return "播出时刻超出授权窗口"
    if not content_only:
        return "原片分钟超出授权内容范围"
    return "播出时刻与原片分钟分属不同授权"


def evaluate(segments, rights, scope):
    """Return the per-minute rights decision for a cut.

    Every broadcast minute of every segment is checked separately.  A minute is
    licensed only when one single grant covers both its broadcast instant and
    its mapped source minute.  Repeating a clip produces independent checks at
    each airing's own broadcast time.
    """
    parsed_rights = [{
        **grant,
        "starts_at": parse_time(grant["starts_at"], ""),
        "ends_at": parse_time(grant["ends_at"], ""),
    } for grant in rights]
    segment_results = []
    blockers = []
    mapping = []
    total_minutes = 0
    blocked_total = 0
    authorized_count = 0
    blocked_count = 0
    for segment in segments:
        broadcast = parse_time(segment["broadcast_starts_at"], "")
        source_start = segment["source_start_minute"]
        duration = segment["source_end_minute"] - source_start
        matching = [grant for grant in parsed_rights
                    if grant["film_id"] == segment["film_id"] and _scope_matches(grant, scope)]
        used = Counter()
        minutes = []
        blocked_minutes = 0
        for offset in range(duration):
            instant = broadcast + timedelta(minutes=offset)
            source_minute = source_start + offset
            covering = [grant for grant in matching
                        if grant["starts_at"] <= instant < grant["ends_at"]
                        and grant["source_start_minute"] <= source_minute < grant["source_end_minute"]]
            broadcast_only = [grant for grant in matching
                              if grant["starts_at"] <= instant < grant["ends_at"]]
            content_only = [grant for grant in matching
                            if grant["source_start_minute"] <= source_minute < grant["source_end_minute"]]
            if covering:
                identifiers = sorted(grant["right_id"] for grant in covering)
                for right_id in identifiers:
                    used[right_id] += 1
                minutes.append({
                    "播出时刻": desk_time(instant),
                    "原片分钟": source_minute,
                    "授权依据": "、".join(identifiers),
                    "状态": "已授权",
                })
                continue
            blocked_minutes += 1
            candidates = sorted({grant["right_id"] for grant in (*broadcast_only, *content_only)})
            minutes.append({
                "播出时刻": desk_time(instant),
                "原片分钟": source_minute,
                "授权依据": "、".join(candidates) if candidates else "—",
                "状态": "卡住",
            })
            blockers.append({
                "片段编号": segment["segment_id"],
                "影片编号": segment["film_id"],
                "播出时刻": desk_time(instant),
                "原片分钟": source_minute,
                "原因": _reason(matching, broadcast_only, content_only),
                "相关授权": "、".join(candidates) if candidates else "—",
            })
        total_minutes += duration
        blocked_total += blocked_minutes
        if blocked_minutes:
            blocked_count += 1
        else:
            authorized_count += 1
        segment_results.append({
            "segment_id": segment["segment_id"],
            "film_id": segment["film_id"],
            "status": "卡住发布" if blocked_minutes else "已授权",
            "blocked_minutes": blocked_minutes,
            "duration_minutes": duration,
            "broadcast_starts_at": segment["broadcast_starts_at"],
            "broadcast_ends_at": segment["broadcast_ends_at"],
            "source_start_minute": source_start,
            "source_end_minute": segment["source_end_minute"],
            "rights": [{"right_id": right_id, "minutes": count}
                       for right_id, count in sorted(used.items())],
            "minutes": minutes,
        })
        mapping.extend({"片段编号": segment["segment_id"], **minute} for minute in minutes)

    rows = [{
        "片段编号": result["segment_id"],
        "影片编号": result["film_id"],
        "原片入点分钟": result["source_start_minute"],
        "原片出点分钟": result["source_end_minute"],
        "播出开始": result["broadcast_starts_at"],
        "播出结束": result["broadcast_ends_at"],
        "播出分钟": result["duration_minutes"],
        "授权依据": "、".join(item["right_id"] for item in result["rights"]) or "—",
        "状态": result["status"],
        "卡住分钟": result["blocked_minutes"],
    } for result in segment_results]

    status = "blocked" if blocked_count else "ready"
    summary = (
        f"校核 {len(segment_results)} 个片段，{authorized_count} 个已授权，{blocked_count} 个卡住发布；"
        f"共 {total_minutes} 个播出分钟，其中 {blocked_total} 分钟未落在同一份授权内。"
    )
    return {
        "status": status,
        "summary": summary,
        "metrics": {
            "片段数": len(segment_results),
            "已授权片段": authorized_count,
            "卡住片段": blocked_count,
            "播出分钟": total_minutes,
            "卡住分钟": blocked_total,
            "授权窗口数": len(parsed_rights),
        },
        "blocking_segment_ids": [result["segment_id"] for result in segment_results
                                 if result["blocked_minutes"]],
        "segments": segment_results,
        "sections": [
            {"title": "片段授权明细", "rows": rows},
            {"title": "阻塞分钟明细", "rows": blockers},
            {"title": "逐分钟授权映射", "rows": mapping},
        ],
    }


def evaluate_payload(payload):
    """Validate a whole programme payload and evaluate it."""
    if not isinstance(payload, dict):
        raise ValueError("串映节目须为对象")
    programme = parse_programme(payload)
    segments = parse_segments(payload.get("segments"))
    rights = parse_rights(payload.get("rights"))
    return programme, segments, rights, evaluate(segments, rights, programme)


def basis(result):
    """Compact, publish-time snapshot of the rights basis for a cut."""
    return [{
        "segment_id": row["segment_id"],
        "film_id": row["film_id"],
        "status": row["status"],
        "blocked_minutes": row["blocked_minutes"],
        "broadcast_starts_at": row["broadcast_starts_at"],
        "broadcast_ends_at": row["broadcast_ends_at"],
        "source_start_minute": row["source_start_minute"],
        "source_end_minute": row["source_end_minute"],
        "rights": row["rights"],
    } for row in result["segments"]]
