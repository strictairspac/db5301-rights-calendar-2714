"""Timestamp parsing shared by the screening and montage domains."""

from datetime import datetime, timedelta, timezone
import re

DESK_TIMEZONE = timezone(timedelta(hours=8))
TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}(?::00)?"
    r"(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
)


def parse_time(value, label):
    """Parse an offset-bearing whole-minute timestamp and return it in UTC."""
    if not isinstance(value, str) or not TIMESTAMP.fullmatch(value):
        raise ValueError(f"{label}须使用带时区的 ISO 8601 整分钟")
    try:
        utc_time = datetime.fromisoformat(value).astimezone(timezone.utc)
        utc_time.astimezone(DESK_TIMEZONE)
    except (ValueError, OverflowError) as error:
        raise ValueError(f"{label}的日期、时间或时区超出有效范围") from error
    return utc_time


def desk_time(value):
    return value.astimezone(DESK_TIMEZONE).isoformat(timespec="minutes")


def utc_iso(value):
    return value.astimezone(timezone.utc).isoformat(timespec="minutes")


def add_minutes(value, minutes):
    return value + timedelta(minutes=minutes)
