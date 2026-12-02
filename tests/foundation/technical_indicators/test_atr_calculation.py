"""Wilder ATR using the public library and producer-shaped stock day files."""

from time import monotonic

import pytest

from goldenshare_technical_indicators.calculation.indicators import create_builtin_registry
from goldenshare_technical_indicators.discovery import SourceCapability, describe_calculation
from goldenshare_technical_indicators.errors import (
    CalculationCancelledError, CalculationUnsupportedError, SourceContractError, SourceReadError,
)
from goldenshare_technical_indicators.execution_control import ExecutionControl
from goldenshare_technical_indicators.executor import DuckDBExecutor
from test_nine_turn_calculation import _config, _request, _service, _write_daily_lake


def _atr(period=None):
    return {"calculation_id": "atr", "parameters": {} if period is None else {"period": period}}


@pytest.mark.parametrize("batch_rows", [1, 2, 5])
@pytest.mark.parametrize(("adjustment", "expected"), [
    ("qfq", (None, None, None, 4, 6)),
    ("none", (None, None, None, 109 / 3, 248 / 9)),
])
def test_wilder_seed_and_progress_across_batches(tmp_path, batch_rows, adjustment, expected):
    # The fixture writer uses factors 1,1,2,2,2, yielding these adjusted closes
    # and raw closes 202,206,107,113,123. Since H=L=C, TR is the close jump.
    dates = _write_daily_lake(tmp_path, (101, 103, 107, 113, 123))
    result = _service(_config(tmp_path, batch_rows=batch_rows)).calculate(
        _request(dates[-1], count=5, adjustment=adjustment, calculations=(_atr(3),)))
    assert result.times == dates
    values = dict(result.calculations[0].fields)["value"]
    assert values[:3] == expected[:3]
    assert values[3:] == pytest.approx(expected[3:])


def test_period_one_shares_true_range_and_retains_gap(tmp_path):
    dates = _write_daily_lake(tmp_path, (101, 103, 107, 113, 123))
    service = _service(_config(tmp_path, batch_rows=2))
    result = service.calculate(_request(dates[-1], count=5, calculations=(_atr(1), _atr(3))))
    assert dict(result.calculations[0].fields)["value"] == (None, 2, 4, 6, 10)
    assert dict(result.calculations[1].fields)["value"][-1] == pytest.approx(6)
    assert result.statistics.source_rows == 5
    plan = create_builtin_registry().expand_dependencies(_request(dates[-1], count=5, calculations=(_atr(1), _atr(3))))
    assert [node.definition.calculation_id for node in plan.nodes] == [
        "true_range", "wilder_series", "atr", "wilder_series", "atr",
    ]
    assert plan.nodes[1].dependencies["_series"] == plan.nodes[3].dependencies["_series"] == 0


def test_atr_default_warmup_and_stock_daily_discovery(tmp_path):
    dates = _write_daily_lake(tmp_path, tuple(range(500, 904)))
    config = _config(tmp_path, batch_rows=128)
    service = _service(config)
    description = describe_calculation(create_builtin_registry(), "atr", config=config)
    assert set(description.source_capabilities) == {
        SourceCapability("stock", "day", "none", "stock_daily"),
        SourceCapability("stock", "day", "qfq", "stock_daily"),
    }
    result = service.calculate(_request(dates[-1], count=1, calculations=(_atr(),)))
    assert result.times == dates[-1:]
    assert dict(result.calculations[0].fields)["value"] == pytest.approx((1,))
    assert result.statistics.source_rows == 394
    assert result.source.read_start == dates[-394]
    with pytest.raises(CalculationUnsupportedError):
        service.calculate(_request(dates[-1], kind="index", adjustment="none", calculations=(_atr(),)))


def test_atr_handles_real_short_origin_and_rejects_unreadable_prewarm(tmp_path):
    dates = _write_daily_lake(tmp_path, (101, 103, 107, 113, 123))
    config = _config(tmp_path, batch_rows=2)
    request = _request(dates[-1], count=1, calculations=(_atr(),))
    assert dict(_service(config).calculate(request).calculations[0].fields)["value"] == (None,)
    (tmp_path / f"silver/quote/stock_daily/trade_date={dates[2]}/part-000.parquet").write_bytes(b"bad footer")
    with pytest.raises((SourceReadError, SourceContractError)):
        _service(config).calculate(request)


def test_atr_cancellation_with_incomplete_seed_starts_fresh_on_retry(tmp_path, monkeypatch):
    dates = _write_daily_lake(tmp_path, (101, 103, 107, 113, 123))
    config = _config(tmp_path, batch_rows=2)
    request = _request(dates[-1], count=5, calculations=(_atr(3),))
    baseline = _service(config).calculate(request).calculations
    control = ExecutionControl(arrived_at=monotonic(), config=config)
    execute = DuckDBExecutor.execute

    def cancel_after_seed_state(executor, step):
        result = execute(executor, step)
        if step.name == "update_state" and step.output_tables[0].startswith("ti_wilder_state_"):
            control.request_stop("cancel")
        return result

    with monkeypatch.context() as patch:
        patch.setattr(DuckDBExecutor, "execute", cancel_after_seed_state)
        with pytest.raises(CalculationCancelledError):
            _service(config, control=control).calculate(request)
    assert control.resources_released_at is not None
    retry = _service(config).calculate(request)
    assert retry.calculations == baseline
