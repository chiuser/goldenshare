from types import SimpleNamespace

import pytest

from orchestrator.defs.source_readiness.stk_limit import PROBE_CONTRACT, evaluate_probe
from orchestrator.tushare_download.contracts.stk_limit import STK_LIMIT_CONTRACT
from orchestrator.tushare_download.download_models import (
    DownloadMode,
    DownloadTask,
    PagePosition,
)
from orchestrator.tushare_download.request_builder import RequestBuilder
from orchestrator.tushare_download.task_input import validate_task
from orchestrator.tushare_download.unit_planner import UnitPlanner


@pytest.mark.parametrize(
    ("contract", "limit", "fields"),
    [
        (PROBE_CONTRACT, 1, ("trade_date", "ts_code")),
        (
            STK_LIMIT_CONTRACT,
            5800,
            (
                "trade_date",
                "ts_code",
                "pre_close",
                "up_limit",
                "down_limit",
                "exchange",
                "asset_type",
            ),
        ),
    ],
)
def test_stk_limit_request(contract, limit, fields):
    task = validate_task(
        DownloadTask(
            contract.contract_name, DownloadMode.BY_POINT, points=("2026-12-02",)
        ),
        contract,
        1048576,
    )
    planner = UnitPlanner(task, contract)
    try:
        unit = planner.next_unit()
        builder = RequestBuilder(contract)
        request = builder.build_page(
            unit,
            next(builder.iter_inputs(unit)),
            PagePosition(0, offset=0),
            request_fields=fields,
        )
    finally:
        planner.close()
    assert dict(request.params) == {
        "trade_date": "20261202",
        "limit": limit,
        "offset": 0,
    }
    assert request.fields == fields


@pytest.mark.parametrize(
    ("fields", "dates", "reason"),
    [
        (("trade_date", "ts_code"), (), "source_not_published"),
        (("trade_date", "ts_code"), ("20261202",), "ready"),
        (("trade_date", "ts_code"), ("20261201",), "date_mismatch"),
        (("trade_date",), ("20261202",), "invalid_probe_shape"),
        (("trade_date", "ts_code"), ("20261202", "20261202"), "invalid_probe_shape"),
    ],
)
def test_probe_uses_only_matching_single_row(fields, dates, reason):
    # Source audit's first code on 2026-12-02 was 000001.SZ.
    page = SimpleNamespace(
        fields=fields,
        records=tuple(
            SimpleNamespace(
                as_mapping=lambda day=day: {"trade_date": day, "ts_code": "000001.SZ"}
            )
            for day in dates
        ),
    )
    assert evaluate_probe("2026-12-02", page).reason == reason
