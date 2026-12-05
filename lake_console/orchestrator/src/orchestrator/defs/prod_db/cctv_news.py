"""CCTV transcripts from a bounded Prod PostgreSQL read-only transaction."""

from contextlib import contextmanager
from datetime import date

from orchestrator.defs.io.cctv_news import transcript_frame
from orchestrator.defs.resources import ProdPostgresResource
from orchestrator.defs.run_contracts.cctv_news import (
    CCTV_NEWS_BATCH_DAYS,
    CCTV_NEWS_FETCH_ROWS,
    CCTV_NEWS_HISTORY_END,
    CCTV_NEWS_SQL_TIMEOUT_MS,
    CCTV_NEWS_START,
)

_FILTER = "FROM raw_tushare.cctv_news WHERE date >= %s AND date < %s"


class CctvNewsHistorySource:
    def __init__(self, resource: ProdPostgresResource):
        self.resource = resource

    @contextmanager
    def _snapshot(self, start: date, end: date):
        if not (
            CCTV_NEWS_START <= start < end <= CCTV_NEWS_HISTORY_END
            and (end - start).days <= CCTV_NEWS_BATCH_DAYS
        ):
            raise ValueError(
                "CCTV Prod reads require an approved range of at most 30 days"
            )
        with self.resource.connect_readonly_transaction() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"
                )
                cursor.execute(
                    "SET LOCAL statement_timeout = %s", (CCTV_NEWS_SQL_TIMEOUT_MS,)
                )
            yield connection

    def counts(self, start: date, end: date) -> dict[str, int]:
        with self._snapshot(start, end) as connection, connection.cursor() as cursor:
            cursor.execute(
                f"SELECT date, count(*) {_FILTER} GROUP BY date", (start, end)
            )
            return {day.isoformat(): count for day, count in cursor.fetchall()}

    def batches(self, start: date, end: date):
        with (
            self._snapshot(start, end) as connection,
            connection.cursor(name="cctv_news_transcripts") as cursor,
        ):
            cursor.execute(f"SELECT date, title, content {_FILTER}", (start, end))
            while rows := cursor.fetchmany(CCTV_NEWS_FETCH_ROWS):
                yield transcript_frame(rows)
