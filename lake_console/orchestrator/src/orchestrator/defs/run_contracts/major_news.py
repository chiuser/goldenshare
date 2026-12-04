"""Stable identities and Shanghai-time ranges for long-form news."""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

MAJOR_NEWS_ASSET = "silver_major_news"
MAJOR_NEWS_CHECK = "silver_major_news_file_exists_check"
MAJOR_NEWS_JOB = "silver_major_news_update_job"
MAJOR_NEWS_SCHEDULE = "silver_major_news_update_schedule"
MAJOR_NEWS_CONTRACT_NAME = "standardized_major_news_by_shanghai_publication_date_v1"
MAJOR_NEWS_START = date(2026, 1, 1)
MAJOR_NEWS_TIMEZONE = "Asia/Shanghai"
MAJOR_NEWS_CRON = "*/30 * * * *"
MAJOR_NEWS_FETCH_ROWS = 128
MAJOR_NEWS_SQL_TIMEOUT_MS = 15_000
SHANGHAI = ZoneInfo(MAJOR_NEWS_TIMEZONE)
UPDATE_INTERVAL = timedelta(minutes=30)
LOOKBACK = timedelta(minutes=270)


def publication_day(key: str) -> date:
    day = date.fromisoformat(key)
    if day < MAJOR_NEWS_START or day.isoformat() != key:
        raise ValueError(f"Invalid major news publication date: {key}")
    return day


def midnight(day: date) -> datetime:
    return datetime.combine(day, time.min, SHANGHAI)


def date_keys(start: datetime, end: datetime) -> tuple[str, ...]:
    first = start.astimezone(SHANGHAI).date()
    last = (end.astimezone(SHANGHAI) - timedelta(microseconds=1)).date()
    return tuple(
        (first + timedelta(days=offset)).isoformat()
        for offset in range((last - first).days + 1)
    )


def window_start(boundary: datetime) -> datetime:
    return max(midnight(MAJOR_NEWS_START), boundary - LOOKBACK)


def update_boundary(value: str) -> datetime:
    boundary = datetime.fromisoformat(value)
    if boundary.tzinfo is None:
        raise ValueError("Major news update boundary must include its UTC offset")
    boundary = boundary.astimezone(SHANGHAI)
    if (
        boundary.minute % 30
        or boundary.second
        or boundary.microsecond
        or boundary < midnight(MAJOR_NEWS_START)
    ):
        raise ValueError("Major news update boundary must be on a Shanghai half-hour")
    return boundary
