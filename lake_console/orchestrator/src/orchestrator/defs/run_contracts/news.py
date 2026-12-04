"""Stable identities and Shanghai-time ranges for news flash."""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

NEWS_ASSET = "silver_news"
NEWS_CHECK = "silver_news_file_exists_check"
NEWS_JOB = "silver_news_update_job"
NEWS_SCHEDULE = "silver_news_update_schedule"
NEWS_CONTRACT_NAME = "standardized_news_by_shanghai_publication_date_v1"
NEWS_START = date(2022, 1, 1)
NEWS_TIMEZONE = "Asia/Shanghai"
NEWS_CRON = "*/30 * * * *"
NEWS_FETCH_ROWS = 512
NEWS_INVENTORY_DAYS = 3
NEWS_SQL_TIMEOUT_MS = 15_000
SHANGHAI = ZoneInfo(NEWS_TIMEZONE)
LOOKBACK = timedelta(minutes=30)


def publication_day(key: str) -> date:
    day = date.fromisoformat(key)
    if day < NEWS_START or day.isoformat() != key:
        raise ValueError(f"Invalid news flash publication date: {key}")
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
    return max(midnight(NEWS_START), boundary - LOOKBACK)


def update_boundary(value: str) -> datetime:
    boundary = datetime.fromisoformat(value)
    if boundary.tzinfo is None:
        raise ValueError("News flash update boundary must include its UTC offset")
    boundary = boundary.astimezone(SHANGHAI)
    if (
        boundary.minute % 30
        or boundary.second
        or boundary.microsecond
        or boundary < midnight(NEWS_START)
    ):
        raise ValueError("News flash update boundary must be on a Shanghai half-hour")
    return boundary
