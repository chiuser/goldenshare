"""One HTTP request to detect the first published row of a trade day."""

from dataclasses import dataclass, replace
from time import monotonic

from orchestrator.tushare_download.configuration import ConfigurationLoader
from orchestrator.tushare_download.contracts.stk_limit import STK_LIMIT_CONTRACT
from orchestrator.tushare_download.dataset_transport_mapping import (
    BINDINGS,
    DatasetTransportMapping,
)
from orchestrator.tushare_download.download_models import (
    DownloadMode,
    DownloadTask,
    PagePosition,
    RequestCounters,
    SessionCounters,
    UnitCounters,
)
from orchestrator.tushare_download.download_session import SessionControl
from orchestrator.tushare_download.http_transport import HttpProTransport
from orchestrator.tushare_download.request_builder import RequestBuilder
from orchestrator.tushare_download.source_transport import SystemClock
from orchestrator.tushare_download.task_input import validate_task
from orchestrator.tushare_download.unit_memory import UnitMemory
from orchestrator.tushare_download.unit_planner import UnitPlanner

PROBE_FIELDS = ("trade_date", "ts_code")
PROBE_CONTRACT = replace(
    STK_LIMIT_CONTRACT,
    contract_name="stk_limit_probe",
    pagination=replace(STK_LIMIT_CONTRACT.pagination, effective_limit=1, offset_step=1),
)


@dataclass(frozen=True, slots=True)
class StkLimitProbe:
    reason: str
    rows: int = 0
    retry_after_seconds: float = 0

    @property
    def ready(self) -> bool:
        return self.reason == "ready"


def evaluate_probe(day, page) -> StkLimitProbe:
    count = len(page.records)
    if page.fields != PROBE_FIELDS or count > 1:
        return StkLimitProbe("invalid_probe_shape", count)
    if not count:
        return StkLimitProbe("source_not_published")
    row = page.records[0].as_mapping()
    if row["trade_date"] != day.replace("-", ""):
        return StkLimitProbe("date_mismatch", count)
    code = row["ts_code"]
    if not isinstance(code, str) or not code.strip():
        return StkLimitProbe("invalid_security_code", count)
    return StkLimitProbe("ready", count)


def probe_stk_limit(day: str, *, deadline: float) -> StkLimitProbe:
    config = ConfigurationLoader.load_configuration()
    remaining = deadline - monotonic()
    if remaining <= 0:
        return StkLimitProbe("probe_budget_exhausted")
    config = replace(
        config,
        connect_timeout_seconds=min(config.connect_timeout_seconds, remaining),
        read_timeout_seconds=min(config.read_timeout_seconds, remaining),
        request_timeout_seconds=min(config.request_timeout_seconds, remaining),
        poll_interval_seconds=min(config.poll_interval_seconds, remaining / 2),
    )
    contract = PROBE_CONTRACT
    task = validate_task(
        DownloadTask(contract.contract_name, DownloadMode.BY_POINT, points=(day,)),
        contract,
        config.max_request_bytes,
    )
    planner = UnitPlanner(task, contract)
    transport = HttpProTransport(SystemClock())
    memory = UnitMemory(config)
    try:
        unit = planner.next_unit()
        builder = RequestBuilder(contract)
        request = builder.build_page(
            unit,
            next(builder.iter_inputs(unit)),
            PagePosition(0, offset=0),
            request_fields=PROBE_FIELDS,
        )
        transport.prepare(
            DatasetTransportMapping(BINDINGS).resolve(contract), config, contract
        )
        result = transport.fetch_page(
            request,
            config,
            memory,
            SessionControl(None, contract.contract_name),
            RequestCounters(SessionCounters(), UnitCounters()),
            1,
        )
        if result.failure is not None:
            retry_after = result.failure.retry_after_at
            return StkLimitProbe(
                result.failure.code.name.lower(),
                retry_after_seconds=max(0, retry_after - monotonic())
                if retry_after
                else 0,
            )
        return evaluate_probe(day, result.page)
    finally:
        transport.close()
        memory.clear()
        planner.close()
