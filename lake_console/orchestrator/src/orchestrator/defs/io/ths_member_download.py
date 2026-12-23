"""Request one trading day from the market or individual boards."""

from contextlib import contextmanager
from decimal import Decimal
from time import monotonic, sleep

from orchestrator.defs.io.ths_index import now
from orchestrator.defs.run_contracts.ths_member import FIELDS, RELEASE_TIME
from orchestrator.tushare_download.contracts.ths_member import PAGE_SIZE
from orchestrator.tushare_download.download_api import TushareDownloader
from orchestrator.tushare_download.download_errors import DownloadErrorCode
from orchestrator.tushare_download.download_models import (
    DownloadControl,
    DownloadMode,
    DownloadProgressEvent,
    DownloadTask,
)

# Tushare doc 261: 200 requests/minute across both modes.
INTERVAL = 60 / 200


class MarketMismatch(ValueError):
    """Market rows cannot establish the membership of the day."""


def retryable(error):
    return (
        error.details.retry_exhausted
        and not error.details.cleanup_errors
        and error.code
        in (
            DownloadErrorCode.TRANSIENT_SOURCE,
            DownloadErrorCode.RATE_LIMIT,
            DownloadErrorCode.NO_VALID_RESPONSE,
        )
    )


def check_weight(v):
    if v is not None and (
        type(v) not in (int, Decimal)
        or abs(v) >= 1000000
        or Decimal(v) != Decimal(v).quantize(Decimal("0.000001"))
    ):
        raise ValueError("同花顺板块成分权重无法无损写入 DECIMAL(12,6)")


def require_snapshot_day(day):
    at = now()
    if day > at.date().isoformat() or (
        day == at.date().isoformat() and at.time() < RELEASE_TIME
    ):
        raise ValueError(f"{day} 同花顺板块成分尚未到采集时间")
    return at.isoformat()


def check_response(result):
    if not result.observed_field_sets or any(
        sorted(fields) != sorted(FIELDS) for fields in result.observed_field_sets
    ):
        raise ValueError("同花顺板块成分响应字段不符")
    if not result.termination.all_scopes_complete:
        raise MarketMismatch("同花顺板块成分分页不完整")


class MemberDownload:
    """One public client, one clock and sequential sessions for the same day."""

    def __init__(self, day, cancelled, log):
        self.day = day
        self.cancelled = cancelled
        self.log = log
        self.client = TushareDownloader.load()
        self.last_start = None
        self.stopped = False
        self.requests = self.retries = 0

    def _pace(self):
        if self.last_start is not None:
            delay = self.last_start + INTERVAL - monotonic()
            if delay > 0:
                sleep(delay)
        self.last_start = monotonic()

    def _progress(self, event):
        if event.event == DownloadProgressEvent.UNIT_COMPLETED:
            return
        self.stopped = self.cancelled()
        if self.stopped:
            return
        observed = monotonic()
        try:
            self.log(
                f"{self.day} 同花顺板块成分 {event.current_scope.object_code or '全市场'} "
                f"单元={event.unit_ordinal}/{event.total_units} 偏移={event.page_position.offset} "
                f"会话请求={event.request_count} 重试={event.retry_count} 行数={event.unit_row_count} 错误={event.error_code}"
            )
        finally:
            # The public component schedules retries before invoking observers.
            # Include logging time in this page, never in the next request's budget.
            if event.event == DownloadProgressEvent.RETRY_SCHEDULED:
                self.last_start = max(monotonic(), observed + event.retry_delay_seconds)
            elif event.page_row_count == PAGE_SIZE:
                self._pace()

    def _stop(self):
        return self.stopped

    @contextmanager
    def _session(self, task):
        stream = self.client.download(
            task,
            control=DownloadControl(is_cancelled=self._stop),
            on_progress=self._progress,
        )
        try:
            with stream:
                yield stream
        finally:
            stats = stream.summary
            self.requests += stats.request_count
            self.retries += stats.retry_count
            self.log(
                f"{self.day} 同花顺板块成分 {task.mode.name} 会话结束 "
                f"请求={stats.request_count} 重试={stats.retry_count} 完成单元={stats.completed_units} 耗时={stats.elapsed_seconds:.3f}秒"
            )

    def _next(self, stream):
        if self.cancelled():
            raise InterruptedError(f"{self.day} 同花顺板块成分采集已取消")
        self._pace()
        require_snapshot_day(self.day)
        result = next(stream)
        require_snapshot_day(self.day)
        check_response(result)
        return result

    def market(self):
        with self._session(
            DownloadTask("ths_member", DownloadMode.BY_POINT, points=(self.day,))
        ) as stream:
            return self._next(stream)

    def boards(self, codes):
        if not codes:
            return
        task = DownloadTask(
            "ths_member",
            DownloadMode.BY_OBJECT_POINT,
            objects=tuple(codes),
            points=(self.day,),
        )
        with self._session(task) as stream:
            for code in codes:
                result = self._next(stream)
                if result.unit.object_code != code or any(
                    r.as_mapping()["ts_code"] != code for r in result.records
                ):
                    raise ValueError(f"{code} 同花顺板块成分单查返回错误板块")
                if any(
                    r.as_mapping()["trade_date"] != self.day.replace("-", "")
                    for r in result.records
                ):
                    raise ValueError(f"{code} 同花顺板块成分交易日不符")
                yield code, result

    def confirm(self, codes):
        for code, result in self.boards(codes):
            if result.records:
                for record in result.records:
                    row = record.as_mapping()
                    check_weight(row["weight"])
                    if (
                        not isinstance(row["con_code"], str)
                        or not row["con_code"].strip()
                    ):
                        raise ValueError("同花顺板块成分组合键异常")
                    if row["con_name"] is not None and not isinstance(
                        row["con_name"], str
                    ):
                        raise ValueError("同花顺板块成分字段类型错误 con_name")
                raise MarketMismatch(f"{code} 同花顺板块成分全市场无记录但单查有行")
            yield code, result.statistics
