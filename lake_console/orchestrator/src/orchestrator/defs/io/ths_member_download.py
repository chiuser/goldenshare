"""Request a complete snapshot, then verify only boards without rows."""

from contextlib import contextmanager
from time import monotonic, sleep

from orchestrator.defs.io.ths_index import now
from orchestrator.defs.run_contracts.ths_member import FIELDS, RELEASE_TIME
from orchestrator.tushare_download.contracts.ths_member import PAGE_SIZE
from orchestrator.tushare_download.download_api import TushareDownloader
from orchestrator.tushare_download.download_models import (
    DownloadControl,
    DownloadMode,
    DownloadProgressEvent,
    DownloadTask,
)

# Tushare doc 261: 200 requests/minute across both modes.
INTERVAL = 60 / 200


def require_snapshot_day(day):
    at = now()
    if at.date().isoformat() != day or at.time() < RELEASE_TIME:
        raise ValueError(f"{day} 同花顺板块成分只可在当日更新窗口内请求")
    return at.isoformat()


def check_response(result):
    if (
        not result.termination.all_scopes_complete
        or not result.observed_field_sets
        or any(
            sorted(fields) != sorted(FIELDS) for fields in result.observed_field_sets
        )
    ):
        raise ValueError("同花顺板块成分分页不完整或响应字段不符")


class MemberDownload:
    """One public client, one clock and sequential sessions for the same day."""

    def __init__(self, day, cancelled, log):
        self.day = day
        self.cancelled = cancelled
        self.log = log
        self.client = TushareDownloader.load()
        self.last_start = None
        self.stopped = False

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
        return self.stopped or now().date().isoformat() != self.day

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
        with self._session(DownloadTask("ths_member", DownloadMode.SNAPSHOT)) as stream:
            return self._next(stream)

    def confirm(self, codes):
        if not codes:
            return
        task = DownloadTask("ths_member", DownloadMode.BY_OBJECT, objects=tuple(codes))
        with self._session(task) as stream:
            for code in codes:
                result = self._next(stream)
                if result.unit.object_code != code or any(
                    r.as_mapping()["ts_code"] != code for r in result.records
                ):
                    raise ValueError(f"{code} 同花顺板块成分单查返回错误板块")
                if result.records:
                    raise ValueError(f"{code} 同花顺板块成分全市场无记录但单查有行")
                yield code, result.statistics
