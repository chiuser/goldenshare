"""CR uses the previous typical price and its own directional windows."""

from time import monotonic

import pytest

from goldenshare_technical_indicators.errors import CalculationCancelledError, CalculationUnsupportedError
from goldenshare_technical_indicators.execution_control import ExecutionControl
from goldenshare_technical_indicators.executor import DuckDBExecutor
from goldenshare_technical_indicators.sources.read_context import SourceReadContext
from test_cci_calculation import write_hlcv
from test_nine_turn_calculation import _config, _request, _service, _write_daily_lake
from test_registry_dependencies import instance


@pytest.mark.parametrize("batch_rows", [1, 2, 7])
def test_cr_keeps_both_legs_and_can_return_zero_or_null(tmp_path, batch_rows):
    days = write_hlcv(tmp_path, (
        (12, 8, 10, None), (12, 9, 9, None), (14, 11, 11, None), (11, 8, 11, None),
        (14, 10, 12, None), (15, 12, 12, None), (11, 9, 10, None),
    ))
    result = _service(_config(tmp_path, batch_rows=batch_rows)).calculate(_request(
        days[-1], count=7, calculations=(instance("cr", period=2), instance("cr", period=1))))
    assert result.times == days
    # Typical prices are 10,10,12,10,12,13,10. Bar 2 contributes upward 2 and downward 1.
    expected = (None, None, 600, 100, 100, None, 75)
    assert dict(result.calculations[0].fields)["value"] == expected
    assert dict(result.calculations[1].fields)["value"] == (None, 200, None, 0, None, None, 0)


def test_cr_reuses_adjacent_price_but_sums_distinct_series(tmp_path, monkeypatch):
    days = _write_daily_lake(tmp_path, tuple(range(500, 525)))
    service = _service(_config(tmp_path))
    result = service.calculate(_request(days[-1], calculations=(instance("cr"),)))
    assert result.statistics.source_rows == 21
    assert dict(result.calculations[0].parameters) == {"period": 20}
    assert dict(result.calculations[0].fields)["value"] == (None,)
    with pytest.raises(CalculationUnsupportedError):
        service.calculate(_request(days[-1], kind="index", adjustment="none",
            calculations=(instance("cr"),)))
    executed = []
    execute = DuckDBExecutor.execute

    def record(executor, step):
        executed.append(step.name)
        return execute(executor, step)

    monkeypatch.setattr(DuckDBExecutor, "execute", record)
    result = service.calculate(_request(days[-1], calculations=(instance("cr"), instance("mfi", period=20))))
    assert result.statistics.source_rows == 21
    assert executed.count("adjacent_typical_price") == executed.count("typical_price") == 1
    assert executed.count("rolling_sum") == 4
    assert dict(result.calculations[1].fields)["value"] == (100,)


def test_cancelled_cr_releases_state_and_retries(tmp_path, monkeypatch):
    days = _write_daily_lake(tmp_path, (10, 12, 10, 11, 15, 9))
    config = _config(tmp_path, batch_rows=2)
    request = _request(days[-1], count=6, calculations=(instance("cr", period=2),))
    baseline = _service(config).calculate(request)
    control = ExecutionControl(arrived_at=monotonic(), config=config)
    execute = DuckDBExecutor.execute
    record = SourceReadContext.record_price_rows
    delivered = []

    def cancel_after_movement(executor, step):
        result = execute(executor, step)
        if step.name == "cr_movement":
            control.request_stop("cancel")
        return result

    def count(ctx, rows, **kwargs):
        record(ctx, rows, **kwargs)
        delivered.append(rows)

    with monkeypatch.context() as patch:
        patch.setattr(DuckDBExecutor, "execute", cancel_after_movement)
        patch.setattr(SourceReadContext, "record_price_rows", count)
        with pytest.raises(CalculationCancelledError):
            _service(config, control=control).calculate(request)
    actual = _service(config).calculate(request)
    assert sum(delivered) == 2 and actual.statistics.source_rows == 6
    assert control.resources_released_at is not None
    assert (actual.times, actual.calculations) == (baseline.times, baseline.calculations)
