"""Pure-domain tests for the opening montage rights evaluator."""

import pytest

from src.services import montage


def test_sample_is_fully_licensed():
    programme, segments, rights, result = montage.evaluate_payload(montage.SPEC["sample"])
    assert result["status"] == "ready"
    assert result["metrics"]["卡住分钟"] == 0
    assert result["metrics"]["播出分钟"] == 48
    assert all(row["blocked_minutes"] == 0 for row in result["segments"])


def test_minute_needs_same_grant_for_broadcast_and_source():
    # Variant adds S-06 (F-06 minutes 0-10) whose broadcast straddles two
    # grants: R-M6 covers 19:38-19:43 for source 0-5 and R-M7 covers 19:50-20:00
    # for source 5-10.  Minutes 5-9 have broadcast in R-M6 but source in R-M7,
    # so they must be blocked even though each half is covered by some grant.
    programme = montage.SPEC["sample"]
    segments = montage.parse_segments(montage.SPEC["variant"]["segments"])
    rights = montage.parse_rights(programme["rights"])
    result = montage.evaluate(segments, rights, montage.parse_programme(programme))
    assert result["status"] == "blocked"
    assert result["blocking_segment_ids"] == ["S-06", "S-07"]
    s06 = next(row for row in result["segments"] if row["segment_id"] == "S-06")
    assert s06["blocked_minutes"] == 5
    reasons = {row["原因"] for row in result["sections"][1]["rows"]}
    assert "播出时刻与原片分钟分属不同授权" in reasons
    assert "无同影片、地域和媒介的串映授权" in reasons


def test_repeated_clip_checked_at_each_broadcast_time():
    # S-01 and S-03 reuse F-01 minutes 0-10 at different broadcast times.
    programme = montage.parse_programme(montage.SPEC["sample"])
    segments = montage.parse_segments(montage.SPEC["sample"]["segments"])
    rights = montage.parse_rights(montage.SPEC["sample"]["rights"])
    result = montage.evaluate(segments, rights, programme)
    s01 = next(row for row in result["segments"] if row["segment_id"] == "S-01")
    s03 = next(row for row in result["segments"] if row["segment_id"] == "S-03")
    assert s01["rights"] == [{"right_id": "R-M1", "minutes": 10}]
    # S-03 relies on the same content but a later grant window.
    assert {item["right_id"] for item in s03["rights"]} == {"R-M1", "R-M3"}


def test_wildcard_scope_matches_but_wrong_medium_does_not():
    programme = {"title": "测试", "territory": "上海", "medium": "线上"}
    segments = montage.parse_segments([dict(
        segment_id="S-1", film_id="F-1", source_start_minute=0, source_end_minute=5,
        broadcast_starts_at="2026-12-04T19:00+08:00", broadcast_ends_at="2026-12-04T19:05+08:00")])
    rights = montage.parse_rights([
        dict(right_id="R-1", film_id="F-1", territory="*", medium="线上",
             starts_at="2026-12-04T19:00+08:00", ends_at="2026-12-04T19:05+08:00",
             source_start_minute=0, source_end_minute=5),
        dict(right_id="R-2", film_id="F-1", territory="上海", medium="影院",
             starts_at="2026-12-04T19:00+08:00", ends_at="2026-12-04T19:05+08:00",
             source_start_minute=0, source_end_minute=5),
    ])
    result = montage.evaluate(segments, rights, programme)
    assert result["status"] == "ready"
    assert result["segments"][0]["rights"] == [{"right_id": "R-1", "minutes": 5}]


def test_digest_is_order_independent():
    segments = montage.parse_segments(montage.SPEC["sample"]["segments"])
    assert montage.segment_digest(segments) == montage.segment_digest(list(reversed(segments)))


def test_duration_must_match_source_minutes():
    with pytest.raises(ValueError, match="播出时长须与原片分钟数一致"):
        montage.parse_segments([dict(
            segment_id="S-1", film_id="F-1", source_start_minute=0, source_end_minute=10,
            broadcast_starts_at="2026-12-04T19:00+08:00", broadcast_ends_at="2026-12-04T19:05+08:00")])


def test_overlapping_broadcast_is_rejected():
    with pytest.raises(ValueError, match="播出时段重叠"):
        montage.parse_segments([
            dict(segment_id="S-1", film_id="F-1", source_start_minute=0, source_end_minute=10,
                 broadcast_starts_at="2026-12-04T19:00+08:00", broadcast_ends_at="2026-12-04T19:10+08:00"),
            dict(segment_id="S-2", film_id="F-2", source_start_minute=0, source_end_minute=10,
                 broadcast_starts_at="2026-12-04T19:05+08:00", broadcast_ends_at="2026-12-04T19:15+08:00"),
        ])


def test_duplicate_identifiers_are_rejected():
    with pytest.raises(ValueError, match="重复"):
        montage.parse_segments([
            dict(segment_id="S-1", film_id="F-1", source_start_minute=0, source_end_minute=5,
                 broadcast_starts_at="2026-12-04T19:00+08:00", broadcast_ends_at="2026-12-04T19:05+08:00"),
            dict(segment_id="S-1", film_id="F-2", source_start_minute=0, source_end_minute=5,
                 broadcast_starts_at="2026-12-04T19:05+08:00", broadcast_ends_at="2026-12-04T19:10+08:00"),
        ])


def test_timestamps_require_offset():
    with pytest.raises(ValueError, match="带时区"):
        montage.parse_segments([dict(
            segment_id="S-1", film_id="F-1", source_start_minute=0, source_end_minute=5,
            broadcast_starts_at="2026-12-04T19:00:00", broadcast_ends_at="2026-12-04T19:05:00")])


def test_non_integer_source_minutes_are_rejected():
    with pytest.raises(ValueError, match="非负整数"):
        montage.parse_segments([dict(
            segment_id="S-1", film_id="F-1", source_start_minute=0.5, source_end_minute=5,
            broadcast_starts_at="2026-12-04T19:00+08:00", broadcast_ends_at="2026-12-04T19:05+08:00")])


def test_programme_scope_must_be_concrete():
    with pytest.raises(ValueError, match="具体的地域和媒介"):
        montage.parse_programme({"title": "测试", "territory": "*", "medium": "影院"})
