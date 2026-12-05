"""Stable identities and date boundaries for CCTV transcript files."""

from datetime import date, timedelta

CCTV_NEWS_ASSET = "silver_cctv_news"
CCTV_NEWS_CHECK = "silver_cctv_news_file_exists_check"
CCTV_NEWS_JOB = "silver_cctv_news_update_job"
CCTV_NEWS_SCHEDULE = "silver_cctv_news_update_schedule"
CCTV_NEWS_CONTRACT_NAME = "standardized_cctv_news_by_broadcast_date_v1"
CCTV_NEWS_START = date(2020, 1, 1)
CCTV_NEWS_HISTORY_END = date(2026, 12, 4)
CCTV_NEWS_BATCH_DAYS = 30
CCTV_NEWS_FETCH_ROWS = 512
CCTV_NEWS_SQL_TIMEOUT_MS = 15_000
CCTV_NEWS_TIMEZONE = "Asia/Shanghai"
CCTV_NEWS_CRON = "35 22 * * *"


def broadcast_day(value: str) -> date:
    day = date.fromisoformat(value)
    if value != day.isoformat() or day < CCTV_NEWS_START:
        raise ValueError(f"Invalid CCTV broadcast date: {value}")
    return day


def broadcast_days(start: date, end: date) -> tuple[str, ...]:
    return tuple(
        (start + timedelta(days=offset)).isoformat()
        for offset in range((end - start).days)
    )
