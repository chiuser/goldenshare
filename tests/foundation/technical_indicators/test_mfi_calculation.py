"""Trade-volume weighting, complete rolling sums and typical-price reuse."""

from time import monotonic

import pytest

from goldenshare_technical_indicators.calculation.indicators import create_builtin_registry
from goldenshare_technical_indicators.errors import CalculationCancelledError, CalculationUnsupportedError
from goldenshare_technical_indicators.execution_control import ExecutionControl
from goldenshare_technical_indicators.executor import DuckDBExecutor
from goldenshare_technical_indicators.sources.read_context import SourceReadContext
from test_cci_calculation import write_hlcv
from test_nine_turn_calculation import _config, _request, _service, _write_daily_lake
from test_registry_dependencies import instance


@pytest.mark.parametrize("batch_rows", [1, 2, 5, 8])
def test_mfi_weights_typical_direction_and_only_complete_windows(tmp_path, batch_rows):
    days = write_hlcv(tmp_path, (
        (14, 6, 10, 10), (20, 8, 11, 20), (17, 6, 13, 10), (16, 8, 12, 0),
        (15, 9, 12, 20), (11, 11, 11, None), (10, 10, 10, 20), (11, 11, 11, 20),
    ))
    result = _service(_config(tmp_path, batch_rows=batch_rows)).calculate(_request(
        days[-1], count=8, calculations=(instance("mfi", period=2), instance("mfi", period=1))))
    assert result.times == days
    # Typical prices are 10,13,12,12,12,11,10,11. The third close rises even though TP falls.
    values = dict(result.calculations[0].fields)["value"]
    assert values == (None, None, pytest.approx(100 * 260 / 380), 0.0, None, None, None,
                      pytest.approx(100 * 220 / 420))
    assert dict(result.calculations[1].fields)["value"] == (None, 100, 0, None, None, None, 0, 100)


def test_mfi_shares_tp_and_distinguishes_the_rolling_sum_bindings(tmp_path, monkeypatch):
    days = _write_daily_lake(tmp_path, tuple(range(21, 42)))
    config = _config(tmp_path)
    service = _service(config)
    single = service.calculate(_request(days[-1], calculations=(instance("mfi"),)))
    assert single.statistics.source_rows == 15
    assert dict(single.calculations[0].fields)["value"] == (100,)
    with pytest.raises(CalculationUnsupportedError):
        service.calculate(_request(days[-1], kind="index", adjustment="none",
            calculations=(instance("mfi"),)))
    request = _request(days[-1], count=3, calculations=(
        instance("cci"), instance("mfi"), instance("mfi", period=14), instance("ktn")))
    plan = create_builtin_registry().expand_dependencies(request)
    assert plan.instances[1][1] == plan.instances[2][1]
    sums = [node for node in plan.nodes if node.definition.calculation_id == "rolling_sum"]
    assert [node.series_input.column for node in sums] == ["positive_flow", "negative_flow"]
    assert sums[0].dependencies == sums[1].dependencies
    executed = []
    execute = DuckDBExecutor.execute

    def record(executor, step):
        executed.append(step.name)
        return execute(executor, step)

    monkeypatch.setattr(DuckDBExecutor, "execute", record)
    result = service.calculate(request)
    assert result.statistics.source_rows == 21
    assert executed.count("typical_price") == executed.count("money_flow") == 1
    assert executed.count("adjacent_typical_price") == 1
    assert executed.count("rolling_sum") == 2


def test_cancelled_money_flow_window_releases_state_and_retries(tmp_path, monkeypatch):
    days = _write_daily_lake(tmp_path, (10, 12, 10, 11, 15, 9))
    config = _config(tmp_path, batch_rows=2)
    request = _request(days[-1], count=6, calculations=(instance("mfi", period=3),))
    baseline = _service(config).calculate(request)
    control = ExecutionControl(arrived_at=monotonic(), config=config)
    execute = DuckDBExecutor.execute
    record = SourceReadContext.record_price_rows
    delivered = []

    def cancel_after_sum(executor, step):
        result = execute(executor, step)
        if step.name == "rolling_sum":
            control.request_stop("cancel")
        return result

    def count(ctx, rows, **kwargs):
        record(ctx, rows, **kwargs)
        delivered.append(rows)

    with monkeypatch.context() as patch:
        patch.setattr(DuckDBExecutor, "execute", cancel_after_sum)
        patch.setattr(SourceReadContext, "record_price_rows", count)
        with pytest.raises(CalculationCancelledError):
            _service(config, control=control).calculate(request)
    actual = _service(config).calculate(request)
    assert sum(delivered) == 2 and actual.statistics.source_rows == 6
    assert control.resources_released_at is not None
    assert (actual.times, actual.calculations) == (baseline.times, baseline.calculations)
