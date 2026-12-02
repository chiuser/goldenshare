"""Verify the extracted window at the source origin and across input batches."""

from time import monotonic

import pytest

from goldenshare_technical_indicators.calculation.calculation import SqlStep
from goldenshare_technical_indicators.calculation.indicators.rolling_extrema import RollingExtremaCalculation
from goldenshare_technical_indicators.errors import CalculationCancelledError
from goldenshare_technical_indicators.execution_control import ExecutionControl
from goldenshare_technical_indicators.executor import DuckDBExecutor
from test_nine_turn_calculation import _config, _request, _service, _write_daily_lake
from test_registry_dependencies import instance


@pytest.mark.parametrize("batch_rows", [1, 3, 8])
def test_kdj_consumes_shared_extrema_with_partial_windows(tmp_path, batch_rows, monkeypatch):
    dates = _write_daily_lake(tmp_path, (8, 2, 9, 3, 2, 5))
    service = _service(_config(tmp_path, batch_rows=batch_rows))
    actual_windows = []
    consume = RollingExtremaCalculation.consume

    def capture(calculation, batch, session):
        result = consume(calculation, batch, session)
        name = result.table_name
        actual_windows.extend(session.executor.read_result(SqlStep(
            "select_result", f"SELECT highest,lowest,window_rows FROM {name} ORDER BY seq",
            (), (name,), (), batch.new_row_count,
        ), expected_columns=(("highest", "DOUBLE"), ("lowest", "DOUBLE"), ("window_rows", "DOUBLE")),
            max_rows=batch.new_row_count))
        return result

    monkeypatch.setattr(RollingExtremaCalculation, "consume", capture)
    kdj = instance("kdj", window=3, k_period=1, d_period=1)
    result = service.calculate(_request(dates[-1], count=6, calculations=(kdj,)))
    assert result.times == dates
    assert actual_windows == [(8, 8, 1), (8, 2, 2), (9, 2, 3), (9, 2, 3), (9, 2, 3), (5, 2, 3)]
    expected = (50, 0, 100, 100/7, 0, 100)
    for _, values in result.calculations[0].fields:
        assert values == pytest.approx(expected)


def test_kdj_cancellation_after_extrema_releases_tables_and_retries(tmp_path, monkeypatch):
    dates = _write_daily_lake(tmp_path, (10, 8, 6, 7, 9, 10))
    config = _config(tmp_path, batch_rows=2)
    request = _request(dates[-1], count=6, calculations=(instance("kdj", window=3),))
    expected = _service(config).calculate(request)
    control = ExecutionControl(arrived_at=monotonic(), config=config)
    execute = DuckDBExecutor.execute

    def cancel_after_window(executor, step):
        result = execute(executor, step)
        if step.name == "rolling_extrema":
            control.request_stop("cancel")
        return result

    with monkeypatch.context() as patch:
        patch.setattr(DuckDBExecutor, "execute", cancel_after_window)
        with pytest.raises(CalculationCancelledError):
            _service(config, control=control).calculate(request)
    assert control.resources_released_at is not None
    actual = _service(config).calculate(request)
    assert (actual.times, actual.calculations) == (expected.times, expected.calculations)
