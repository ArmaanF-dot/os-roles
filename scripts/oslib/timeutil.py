"""Europe/London helpers. Cron runs in UTC, so scripts check local time themselves."""
from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo

LONDON = ZoneInfo("Europe/London")


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def london(dt: datetime | None = None) -> datetime:
    dt = dt or now_utc()
    return dt.astimezone(LONDON)


def iso_z(dt: datetime | None = None) -> str:
    dt = dt or now_utc()
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def in_window(start: time, end: time, dt: datetime | None = None) -> bool:
    """True if London local time is within [start, end]."""
    t = london(dt).time()
    return start <= t <= end


def in_poll_window(dt: datetime | None = None) -> bool:
    """The 7am-11pm London window used by the inbox poll, sync and reminders."""
    return in_window(time(7, 0), time(23, 0), dt)
