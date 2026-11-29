"""Per-page adapter for the native Tushare transport and existing rate session."""

from dataclasses import replace
from datetime import date
from time import monotonic

from orchestrator.defs.run_contracts.top10_floatholders import HolderRequest
from orchestrator.tushare_download.configuration import ConfigurationLoader
from orchestrator.tushare_download.contracts.top10_floatholders import (
    TOP10_FLOAT_HOLDERS_CONTRACT,
)
from orchestrator.tushare_download.dataset_transport_mapping import (
    BINDINGS,
    DatasetTransportMapping,
)
from orchestrator.tushare_download.download_errors import DownloadErrorCode
from orchestrator.tushare_download.download_models import (
    DownloadMode,
    DownloadTask,
    PagePosition,
    RequestCounters,
    SessionCounters,
    TimeRange,
    UnitCounters,
)
from orchestrator.tushare_download.download_session import SessionControl
from orchestrator.tushare_download.http_transport import HttpProTransport
from orchestrator.tushare_download.request_builder import RequestBuilder
from orchestrator.tushare_download.source_contract import scalar_matches
from orchestrator.tushare_download.source_transport import SystemClock
from orchestrator.tushare_download.task_input import validate_task
from orchestrator.tushare_download.unit_memory import UnitMemory
from orchestrator.tushare_download.unit_planner import UnitPlanner


class _SendCounters(RequestCounters):
    def __init__(self, session, on_send):
        super().__init__(session, UnitCounters())
        self.on_send = on_send

    def mark_sent(self, attempt_number):
        # This hook runs after preparation, directly before the HTTP send.
        self.on_send()
        super().mark_sent(attempt_number)


class Top10FloatHoldersSource:
    def __init__(self, page_size, on_send):
        contract = TOP10_FLOAT_HOLDERS_CONTRACT
        self.contract = replace(
            contract,
            pagination=replace(
                contract.pagination, effective_limit=page_size, offset_step=page_size
            ),
        )
        self.config = ConfigurationLoader.load_configuration()
        self.counters = SessionCounters()
        self.on_send = on_send
        self.builder = RequestBuilder(self.contract)

    def scope(self, request: HolderRequest):
        task_args = {"objects": (request.ts_code,)}
        if len(request.periods) == 2:
            mode = DownloadMode.BY_OBJECT_RANGE
            task_args["time_range"] = TimeRange(*request.periods)
        elif request.periods:
            mode = DownloadMode.BY_OBJECT_POINT
            task_args["points"] = request.periods
        else:
            mode = DownloadMode.BY_OBJECT
        task = validate_task(
            DownloadTask(self.contract.contract_name, mode, **task_args),
            self.contract,
            self.config.max_request_bytes,
        )
        planner = UnitPlanner(task, self.contract)
        try:
            unit = planner.next_unit()
            return unit, next(self.builder.iter_inputs(unit))
        finally:
            planner.close()

    def page(self, scope, offset, attempt, remaining_seconds):
        if remaining_seconds <= 0:
            raise ValueError("下载时间预算已用尽")
        unit, request_input = scope
        request = self.builder.build_page(
            unit, request_input, PagePosition(0, offset=offset)
        )
        config = replace(
            self.config,
            connect_timeout_seconds=min(
                self.config.connect_timeout_seconds, remaining_seconds
            ),
            read_timeout_seconds=min(
                self.config.read_timeout_seconds, remaining_seconds
            ),
            request_timeout_seconds=min(
                self.config.request_timeout_seconds, remaining_seconds
            ),
            poll_interval_seconds=min(
                self.config.poll_interval_seconds, remaining_seconds / 2
            ),
        )
        transport = HttpProTransport(SystemClock())
        memory = UnitMemory(config)
        try:
            transport.prepare(
                DatasetTransportMapping(BINDINGS).resolve(self.contract),
                config,
                self.contract,
            )
            outcome = transport.fetch_page(
                request,
                config,
                memory,
                SessionControl(None, self.contract.contract_name),
                _SendCounters(self.counters, self.on_send),
                attempt,
            )
            if outcome.failure is not None:
                failure = outcome.failure
                if failure.retry_after_at is not None:
                    remaining = max(failure.retry_after_at - monotonic(), 0)
                    raise ValueError(
                        f"源站 Retry-After，至少 {remaining:.1f} 秒后可重跑"
                    )
                if failure.code == DownloadErrorCode.TRANSIENT_SOURCE:
                    raise TimeoutError("前十大流通股东源站 I/O 超时或暂时失败")
                if failure.code == DownloadErrorCode.RATE_LIMIT:
                    raise RuntimeError("前十大流通股东 source rate limit")
                raise ValueError(f"前十大流通股东源请求失败：{failure.code.name}")
            page = outcome.page
            if page.fields != self.contract.field_names:
                raise ValueError("源返回字段与前十大流通股东契约不一致")
            return [record.as_mapping() for record in page.records]
        finally:
            transport.close()
            memory.clear()


def scoped_rows(rows, request: HolderRequest):
    """Keep source rows verbatim except for the approved automatic range projection."""
    fields = TOP10_FLOAT_HOLDERS_CONTRACT.fields
    kept = []
    for row in rows:
        if any(
            not scalar_matches(row[f.name], f.source_kind, f.nullable) for f in fields
        ):
            raise ValueError("前十大流通股东源记录字段类型错误")
        if row["ts_code"] != request.ts_code:
            raise ValueError("前十大流通股东源记录代码不在请求范围内")
        end_date = row["end_date"]
        day = date.fromisoformat(end_date)
        if end_date != day.strftime("%Y%m%d"):
            raise ValueError("前十大流通股东源报告日期须为 YYYYMMDD")
        period = day.isoformat()
        if not request.periods or period in request.periods:
            kept.append(row)
        elif (
            len(request.periods) != 2
            or not request.periods[0] < period < request.periods[1]
        ):
            raise ValueError("前十大流通股东源报告日期不在请求范围内")
    return kept
