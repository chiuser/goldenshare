"""Bounded read-only Prod history for long-form news."""

from contextlib import contextmanager
from datetime import timedelta

from orchestrator.defs.io.major_news import news_frame
from orchestrator.defs.resources import ProdPostgresResource
from orchestrator.defs.run_contracts.major_news import (
    MAJOR_NEWS_FETCH_ROWS,
    MAJOR_NEWS_SQL_TIMEOUT_MS,
    MAJOR_NEWS_START,
    midnight,
)

_FILTER = "FROM raw_tushare.major_news WHERE pub_time >= %s AND pub_time < %s"


class MajorNewsHistorySource:
    def __init__(self, resource: ProdPostgresResource):
        self.resource = resource

    @contextmanager
    def _snapshot(self, start, stop):
        day_start = midnight(start.date())
        if (
            start.date() < MAJOR_NEWS_START
            or start >= stop
            or stop > day_start + timedelta(days=1)
        ):
            raise ValueError(
                "Major news Prod history reads must be within a single Shanghai publication day"
            )
        with self.resource.connect_readonly_transaction() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"
                )
                cursor.execute(
                    "SET LOCAL statement_timeout = %s", (MAJOR_NEWS_SQL_TIMEOUT_MS,)
                )
            yield connection

    def count(self, start, stop):
        with self._snapshot(start, stop) as connection, connection.cursor() as cursor:
            cursor.execute(f"SELECT count(*) {_FILTER}", (start, stop))
            return cursor.fetchone()[0]

    def batches(self, start, stop):
        with (
            self._snapshot(start, stop) as connection,
            connection.cursor(name="major_news_history") as cursor,
        ):
            cursor.execute(
                f"SELECT src, pub_time, title, content, url {_FILTER}", (start, stop)
            )
            while rows := cursor.fetchmany(MAJOR_NEWS_FETCH_ROWS):
                yield news_frame(rows)
