"""EMA seeds, EXPMA periods and internal bindings through the real engine."""

from decimal import Decimal

import pytest

from goldenshare_technical_indicators.calculation.calculation import SeriesInput
from goldenshare_technical_indicators.calculation.indicators import create_builtin_registry
from goldenshare_technical_indicators.calculation.indicators.ema import (
    EMASeriesCalculation, SERIES_DEFINITION, ema_dependency,
)
from goldenshare_technical_indicators.errors import CalculationUnsupportedError, RequestInvalidError
from test_nine_turn_calculation import _config, _request, _service, _write_daily_lake
from test_registry_dependencies import BorrowedPriceCalculation, definition, frozen_registry, instance, request


@pytest.mark.parametrize("batch_rows", [1, 4])
@pytest.mark.parametrize("adjustment", ["none", "qfq"])
def test_public_ema_first_price_and_expma_periods(tmp_path, batch_rows, adjustment):
    closes = (101, 103, 107, 113, 123)
    dates = _write_daily_lake(tmp_path, closes)
    periods = (1, 12, 50, 20)
    calculations = tuple(instance("ema", period=n) for n in periods)
    result = _service(_config(tmp_path, batch_rows=batch_rows)).calculate(
        _request(dates[-1], count=5, adjustment=adjustment, calculations=calculations))
    assert result.times == dates and result.statistics.source_rows == 5
    assert len(result.calculations) == len(periods)
    if adjustment == "none":
        closes = (202, 206, 107, 113, 123)
    for period, calculation in zip(periods, result.calculations, strict=True):
        alpha = Decimal(2) / Decimal(period + 1)
        reference = [Decimal(closes[0])]
        for close in closes[1:]:
            reference.append(reference[-1] + alpha * (close - reference[-1]))
        assert dict(calculation.fields)["value"] == pytest.approx(tuple(map(float, reference)))


def test_ema_default_and_long_period_history(tmp_path):
    dates = _write_daily_lake(tmp_path, tuple(range(500, 904)))
    service = _service(_config(tmp_path, batch_rows=128))
    default = service.calculate(_request(dates[-1], calculations=(instance("ema"),)))
    assert default.statistics.source_rows == 192
    assert dict(default.calculations[0].parameters) == {"period": 20}
    long = service.calculate(_request(dates[-1], calculations=(instance("ema", period=250),)))
    assert long.statistics.source_rows == 404 and long.source.read_start == dates[0]
    registry = create_builtin_registry()
    assert not registry.resolve("ema").supports_source("index", "day", "none")
    with pytest.raises(CalculationUnsupportedError):
        registry.resolve("ema_series")


def test_bound_series_use_column_producer_and_coordinates_in_identity():
    a = ema_dependency("a", 20, SeriesInput("high"))
    b = ema_dependency("b", 20, SeriesInput("high"))
    c = ema_dependency("c", 20, SeriesInput("low"))
    d = ema_dependency("d", 20, SeriesInput("high", centered=True))
    af = ema_dependency("af", 20, SeriesInput("value", a))
    bf = ema_dependency("bf", 20, SeriesInput("value", b))
    cf = ema_dependency("cf", 20, SeriesInput("offset_value", b))
    registry = frozen_registry(
        (definition(), lambda p: BorrowedPriceCalculation(p, (a, b, c, d, af, bf, cf))),
        (SERIES_DEFINITION, EMASeriesCalculation),
    )
    plan = registry.expand_dependencies(request(instance()))
    assert dict(plan.nodes[-1].dependencies) == {"a": 0, "b": 0, "c": 1, "d": 2, "af": 3, "bf": 3, "cf": 4}
    assert dict(plan.nodes[3].dependencies) == {"_series": 0}
    invalid = ema_dependency("invalid", 20, SeriesInput("missing", a))
    registry = frozen_registry(
        (definition(), lambda p: BorrowedPriceCalculation(p, (invalid,))),
        (SERIES_DEFINITION, EMASeriesCalculation),
    )
    with pytest.raises(RequestInvalidError, match="series column"):
        registry.expand_dependencies(request(instance()))
