"""VR splits flat volume and reuses the close change calculated for RSI."""

from time import monotonic

import pytest

from goldenshare_technical_indicators.errors import CalculationCancelledError, CalculationUnsupportedError
from goldenshare_technical_indicators.execution_control import ExecutionControl
from goldenshare_technical_indicators.executor import DuckDBExecutor
from goldenshare_technical_indicators.sources.read_context import SourceReadContext
from test_cci_calculation import write_hlcv
from test_nine_turn_calculation import _config, _request, _service, _write_daily_lake
from test_registry_dependencies import instance


@pytest.mark.parametrize("batch_rows", [1, 3, 6, 13])
def test_vr_splits_flat_volume_and_keeps_missing_rows_in_the_window(tmp_path, batch_rows):
    closes = (10, 11, 10, 10, 10, 11, 12, 13, 13, 12, 12, 13, 12)
    volumes = (10, 300, 100, 100, 0, 20, 30, 40, 20, None, 15, 20, 40)
    days = write_hlcv(tmp_path, tuple((c, c, c, v) for c, v in zip(closes, volumes, strict=True)))
    result = _service(_config(tmp_path, batch_rows=batch_rows)).calculate(_request(
        days[-1], count=13, calculations=(instance("vr", period=3), instance("vr", period=1))))
    assert result.times == days
    # The first complete window has 300 up, 100 down, and 100 flat.
    assert dict(result.calculations[0].fields)["value"] == (
        None, None, None, pytest.approx(700 / 3), pytest.approx(100 / 3), 140, None, None, 800,
        None, None, None, pytest.approx(1100 / 19),
    )
    assert dict(result.calculations[1].fields)["value"] == (
        None, None, 0, 100, None, None, None, None, 100, None, 100, None, 0,
    )


def test_vr_default_history_and_shared_close_change(tmp_path, monkeypatch):
    days = _write_daily_lake(tmp_path, tuple(range(21, 51)))
    service = _service(_config(tmp_path))
    result = service.calculate(_request(days[-1], calculations=(instance("vr"),)))
    assert result.statistics.source_rows == 27
    assert dict(result.calculations[0].parameters) == {"period": 26}
    assert dict(result.calculations[0].fields)["value"] == (None,)
    with pytest.raises(CalculationUnsupportedError):
        service.calculate(_request(days[-1], kind="index", adjustment="none", calculations=(instance("vr"),)))

    executed = []
    execute = DuckDBExecutor.execute

    def record(executor, step):
        executed.append(step.name)
        return execute(executor, step)

    monkeypatch.setattr(DuckDBExecutor, "execute", record)
    result = service.calculate(_request(days[-1], calculations=(instance("rsi"), instance("vr"))))
    assert result.statistics.source_rows == 30
    assert executed.count("close_change") == executed.count("volume_by_direction") == 1
    assert executed.count("rolling_sum") == 3
    assert dict(result.calculations[0].fields)["value"] == (100,)


def test_cancelled_vr_releases_state_and_retries(tmp_path, monkeypatch):
    days = _write_daily_lake(tmp_path, (10, 12, 10, 11, 15, 9))
    config = _config(tmp_path, batch_rows=2)
    request = _request(days[-1], count=6, calculations=(instance("vr", period=2),))
    baseline = _service(config).calculate(request)
    control = ExecutionControl(arrived_at=monotonic(), config=config)
    execute = DuckDBExecutor.execute
    record = SourceReadContext.record_price_rows
    delivered = []

    def cancel_after_direction(executor, step):
        result = execute(executor, step)
        if step.name == "volume_by_direction":
            control.request_stop("cancel")
        return result

    def count(ctx, rows, **kwargs):
        record(ctx, rows, **kwargs)
        delivered.append(rows)

    with monkeypatch.context() as patch:
        patch.setattr(DuckDBExecutor, "execute", cancel_after_direction)
        patch.setattr(SourceReadContext, "record_price_rows", count)
        with pytest.raises(CalculationCancelledError):
            _service(config, control=control).calculate(request)
    actual = _service(config).calculate(request)
    assert sum(delivered) == 2 and actual.statistics.source_rows == 6
    assert control.resources_released_at is not None
    assert (actual.times, actual.calculations) == (baseline.times, baseline.calculations)
