"""Bounded read-only Prod history for news flash."""

from contextlib import contextmanager
from datetime import timedelta

from orchestrator.defs.io.news import news_frame
from orchestrator.defs.resources import ProdPostgresResource
from orchestrator.defs.run_contracts.news import (
    NEWS_FETCH_ROWS,
    NEWS_INVENTORY_DAYS,
    NEWS_SQL_TIMEOUT_MS,
    NEWS_START,
    midnight,
)

_FILTER = "FROM raw_tushare.news WHERE news_time >= %s AND news_time < %s"


class NewsHistorySource:
    def __init__(self, resource: ProdPostgresResource):
        self.resource = resource

    @contextmanager
    def _snapshot(self, start, stop, *, days=1):
        day_start = midnight(start.date())
        if (
            start.date() < NEWS_START
            or start >= stop
            or stop > day_start + timedelta(days=days)
        ):
            raise ValueError(
                "News flash Prod history read exceeds its Shanghai date window"
            )
        with self.resource.connect_readonly_transaction() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"
                )
                cursor.execute(
                    "SET LOCAL statement_timeout = %s", (NEWS_SQL_TIMEOUT_MS,)
                )
            yield connection

    def count(self, start, stop):
        with self._snapshot(start, stop) as connection, connection.cursor() as cursor:
            cursor.execute(f"SELECT count(*) {_FILTER}", (start, stop))
            return cursor.fetchone()[0]

    def inventory(self, start, stop):
        counts = {}
        while start < stop:
            end = min(stop, start + timedelta(days=NEWS_INVENTORY_DAYS))
            with (
                self._snapshot(start, end, days=NEWS_INVENTORY_DAYS) as connection,
                connection.cursor() as cursor,
            ):
                cursor.execute(
                    f"""SELECT CAST(timezone('Asia/Shanghai', news_time) AS DATE), count(*)
                    {_FILTER} GROUP BY 1""",
                    (start, end),
                )
                counts.update(
                    (day.isoformat(), rows) for day, rows in cursor.fetchall()
                )
            start = end
        return counts

    def batches(self, start, stop):
        with (
            self._snapshot(start, stop) as connection,
            connection.cursor(name="news_history") as cursor,
        ):
            cursor.execute(
                f"SELECT src, news_time, title, content, channels, score {_FILTER}",
                (start, stop),
            )
            while rows := cursor.fetchmany(NEWS_FETCH_ROWS):
                yield news_frame(rows)
