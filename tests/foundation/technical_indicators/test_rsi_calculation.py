"""RSI gain/loss bindings, Wilder initialization and finite history."""

import pytest

from goldenshare_technical_indicators.calculation.indicators import create_builtin_registry
from goldenshare_technical_indicators.errors import CalculationUnsupportedError
from test_nine_turn_calculation import _config, _request, _service, _write_daily_lake
from test_registry_dependencies import instance


@pytest.mark.parametrize("batch_rows", [1, 2, 8])
def test_rsi_counts_zero_observations_and_preserves_first_null(tmp_path, batch_rows):
    dates = _write_daily_lake(tmp_path, (10, 12, 12, 11, 14))
    result = _service(_config(tmp_path, batch_rows=batch_rows)).calculate(_request(dates[-1], count=5,
        calculations=(instance("rsi", period=2), instance("rsi", period=1))))
    shared = dict(result.calculations[0].fields)["value"]
    assert shared[:2] == (None, None)
    assert shared[2:] == pytest.approx((100, 50, 87.5))
    assert dict(result.calculations[1].fields)["value"] == (None, 100, 50, 0, 100)


def test_rsi_default_history_and_independent_columns(tmp_path):
    dates = _write_daily_lake(tmp_path, tuple(range(400, 674)))
    service = _service(_config(tmp_path))
    request = _request(dates[-1], calculations=(instance("rsi"), instance("rsi", period=14)))
    result = service.calculate(request)
    assert result.statistics.source_rows == 271
    assert result.source.read_start == dates[-271]
    assert dict(result.calculations[0].fields)["value"] == pytest.approx((100,))
    plan = create_builtin_registry().expand_dependencies(request)
    assert plan.instances[0][1] == plan.instances[1][1]
    smooth = tuple(node for node in plan.nodes if node.definition.calculation_id == "wilder_series")
    assert [node.series_input.column for node in smooth] == ["gain", "loss"]
    assert smooth[0].dependencies == smooth[1].dependencies
    with pytest.raises(CalculationUnsupportedError):
        service.calculate(_request(dates[-1], kind="index", adjustment="none", calculations=(instance("rsi"),)))


def test_rsi_long_flat_reference_exposes_finite_window_limit(tmp_path):
    closes = (10, 15, 20) + (20,) * 114
    dates = _write_daily_lake(tmp_path, closes)
    service = _service(_config(tmp_path, batch_rows=47))
    rsi = (instance("rsi", period=6),)
    full = service.calculate(_request(dates[-1], count=len(dates), calculations=rsi))
    finite = service.calculate(_request(dates[-1], count=1, calculations=rsi))
    assert finite.statistics.source_rows == 112
    assert dict(full.calculations[0].fields)["value"][-1] == pytest.approx(100)
    assert dict(finite.calculations[0].fields)["value"] == (50,)
