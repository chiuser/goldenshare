"""DFMA shares raw means and keeps its derived window distinct."""

from dataclasses import replace
from fractions import Fraction
from random import Random

import pytest

from goldenshare_technical_indicators.calculation.indicators import create_builtin_registry
from goldenshare_technical_indicators.discovery import SourceCapability, describe_calculation
from goldenshare_technical_indicators.errors import CalculationUnsupportedError, RequestInvalidError, ResourceLimitError
from goldenshare_technical_indicators.executor import DuckDBExecutor
from test_nine_turn_calculation import _config, _request, _service, _write_daily_lake
from test_registry_dependencies import instance


@pytest.mark.parametrize("batch_rows", [1, 2, 6])
def test_dfma_first_main_value_and_first_signal_have_distinct_windows(tmp_path, batch_rows):
    days = _write_daily_lake(tmp_path, (100, 105, 110, 100, 120, 130))
    result = _service(_config(tmp_path, batch_rows=batch_rows)).calculate(_request(
        days[-1], count=6, calculations=(instance("dfma", fast=2, slow=3, signal=2),
                                        instance("dfma", fast=2, slow=3, signal=1))))
    assert result.times == days
    first, second = [dict(series.fields) for series in result.calculations]
    assert first["value"] == (None, None, 2.5, 0, 0, pytest.approx(25 / 3))
    assert first["signal"] == (None, None, None, 1.25, 0, pytest.approx(25 / 6))
    assert second["signal"] == second["value"] == first["value"]


def test_dfma_shares_means_but_keeps_sums_for_three_distinct_main_lines(tmp_path, monkeypatch):
    days = _write_daily_lake(tmp_path, (100, 105, 110, 100, 120))
    execute = DuckDBExecutor.execute
    executed = []

    def record(executor, step):
        executed.append(step.name)
        return execute(executor, step)

    monkeypatch.setattr(DuckDBExecutor, "execute", record)
    result = _service(_config(tmp_path)).calculate(_request(days[-1], count=2, calculations=(
        instance("dfma", fast=2, slow=3, signal=2), instance("roc", period=2, signal=2),
        instance("mtm", period=2, signal=2), instance("ma", period=2), instance("boll", period=3),
    )))
    assert result.statistics.source_rows == 5
    assert executed.count("dfma_difference") == executed.count("close_lag") == 1
    assert executed.count("rolling_mean") == 2
    assert executed.count("rolling_sum") == executed.count("series_sma") == 3
    dfma, roc, mtm, *_ = [dict(series.fields) for series in result.calculations]
    assert dfma["signal"] == (1.25, 0)
    assert roc["signal"] == pytest.approx((55 / 21, 500 / 231))
    assert mtm["signal"] == (2.5, 2.5)


def test_dfma_keeps_two_decimal_display_at_half_cent_across_pages(tmp_path):
    cents = Random(9).choices(range(110000, 170000), k=140)
    days = _write_daily_lake(tmp_path, tuple(value / 100 for value in cents))
    calculation = (instance("dfma"),)
    first = _service(_config(tmp_path, batch_rows=140)).calculate(
        _request(days[132], count=60, calculations=calculation))
    for batch_rows in (32, 140):
        second = _service(_config(tmp_path, batch_rows=batch_rows)).calculate(
            _request(days[-1], count=60, calculations=calculation))
        assert first.statistics.source_rows == second.statistics.source_rows == 118
        overlap = set(first.times) & set(second.times)
        assert len(overlap) == 53
        for (name, before), (_, after) in zip(first.calculations[0].fields, second.calculations[0].fields, strict=True):
            old = dict(zip(first.times, before, strict=True))
            new = dict(zip(second.times, after, strict=True))
            if name == "value":
                # By exact cent totals the difference at position 101 is -74.905.
                assert old[days[100]] == pytest.approx(-14981 / 200, abs=1e-10)
            assert all(f"{old[day]:.2f}" == f"{new[day]:.2f}" for day in overlap)


def test_shared_mean_preserves_prices_outside_the_exact_accumulator_range(tmp_path):
    closes = (0, 1e-30, 0, 1e16, 0, 3, 6, 12, 18)
    days = _write_daily_lake(tmp_path, closes)
    calculations = (instance("ma", period=2), instance("boll", period=2))
    for cutoff, batch_rows in ((7, 2), (8, 9)):
        result = _service(_config(tmp_path, batch_rows=batch_rows)).calculate(
            _request(days[cutoff], count=7, calculations=calculations))
        expected = tuple(float((Fraction(closes[i-1]) + Fraction(closes[i])) / 2)
                         for i in range(cutoff - 6, cutoff + 1))
        assert dict(result.calculations[0].fields)["value"] == expected
        assert dict(result.calculations[1].fields)["middle"] == expected
    assert expected[0] > 0


def test_dfma_default_history_and_scope_validation(tmp_path):
    days = _write_daily_lake(tmp_path, tuple(range(10, 72)))
    config = _config(tmp_path)
    service = _service(config)
    result = service.calculate(_request(days[-1], calculations=(instance("dfma"),)))
    assert result.statistics.source_rows == 59
    assert dict(result.calculations[0].parameters) == {"fast": 10, "slow": 50, "signal": 10}
    assert dict(result.calculations[0].fields) == {"value": (20,), "signal": (20,)}
    registry = create_builtin_registry()
    description = describe_calculation(registry, "dfma", config=config)
    assert set(description.source_capabilities) == {
        SourceCapability("stock", "day", "none", "stock_daily"),
        SourceCapability("stock", "day", "qfq", "stock_daily"),
    }
    assert not registry.resolve_dependency("dfma_difference", "1.0.0").public
    for kind, period, mode in (("index", "day", "none"), ("stock", "week", "qfq"), ("stock", "day", "hfq")):
        with pytest.raises(CalculationUnsupportedError):
            service.calculate(_request(days[-1], kind=kind, period=period, adjustment=mode,
                                       calculations=(instance("dfma"),)))
    with pytest.raises(CalculationUnsupportedError):
        service.calculate(_request(days[-1], calculations=(instance("dfma_difference"),)))
    for params in ({"fast": 3, "slow": 2}, {"fast": 3, "slow": 3}, {"signal": 0}):
        with pytest.raises(RequestInvalidError):
            service.calculate(_request(days[-1], calculations=(instance("dfma", **params),)))
    with pytest.raises(ResourceLimitError):
        _service(replace(config, max_input_rows=4)).calculate(_request(days[-1], calculations=(instance("dfma"),)))
