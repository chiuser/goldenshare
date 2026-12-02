"""BIAS and BBI reuse complete close windows across price batches."""

from dataclasses import replace

import pytest

from goldenshare_technical_indicators.calculation.indicators import create_builtin_registry
from goldenshare_technical_indicators.discovery import SourceCapability, describe_calculation
from goldenshare_technical_indicators.errors import CalculationUnsupportedError, RequestInvalidError, ResourceLimitError
from goldenshare_technical_indicators.executor import DuckDBExecutor
from test_nine_turn_calculation import _config, _request, _service, _write_daily_lake
from test_registry_dependencies import instance


@pytest.mark.parametrize("batch_rows", [1, 2, 5])
def test_bias_and_bbi_first_values_follow_the_full_window(tmp_path, batch_rows):
    days = _write_daily_lake(tmp_path, (100, 105, 110, 100, 120))
    result = _service(_config(tmp_path, batch_rows=batch_rows)).calculate(_request(
        days[-1], count=5, calculations=(instance("bias", period=3), instance("bias", period=1),
                                          instance("bbi", period1=1, period2=2, period3=3, period4=4))))
    assert result.times == days
    bias, instantaneous, bbi = [dict(item.fields)["value"] for item in result.calculations]
    assert bias[:2] == (None, None)
    assert bias[2:] == pytest.approx((100 / 21, -100 / 21, 100 / 11))
    assert instantaneous == (0, 0, 0, 0, 0)
    assert bbi[:3] == (None, None, None)
    assert bbi[3] == 103.4375


def test_zero_mean_is_null_and_repeated_bbi_periods_keep_their_weight(tmp_path):
    days = _write_daily_lake(tmp_path, (0, 0, 3, 3, 3))
    result = _service(_config(tmp_path, batch_rows=1)).calculate(_request(
        days[-1], count=5, calculations=(instance("bias", period=2),
            instance("bbi", period1=1, period2=2, period3=2, period4=2))))
    bias, bbi = [dict(item.fields)["value"] for item in result.calculations]
    assert bias == (None, None, 100, 0, 0)
    assert bbi == (None, 0, 1.875, 3, 3)


@pytest.mark.parametrize(("mode", "expected"), [("none", 30.95), ("qfq", 29.375)])
def test_bbi_uses_same_default_periods_in_both_adjustments(tmp_path, mode, expected):
    days = _write_daily_lake(tmp_path, tuple(range(10, 35)))
    result = _service(_config(tmp_path)).calculate(_request(
        days[-1], adjustment=mode, calculations=(instance("bias"), instance("bbi"))))
    bias, bbi = result.calculations
    assert dict(bias.parameters) == {"period": 6}
    assert dict(bbi.parameters) == {"period1": 3, "period2": 6, "period3": 12, "period4": 20}
    assert dict(bbi.fields)["value"] == (pytest.approx(expected),)
    assert result.statistics.source_rows == 20


def test_bias_and_bbi_share_ma_and_boll_means_per_batch(tmp_path, monkeypatch):
    days = _write_daily_lake(tmp_path, tuple(range(10, 36)))
    service = _service(_config(tmp_path, batch_rows=7))
    existing = (instance("ma"), instance("boll"))
    baseline = service.calculate(_request(days[-1], count=5, calculations=existing))
    executed = []
    execute = DuckDBExecutor.execute

    def record(executor, step):
        executed.append(step.name)
        return execute(executor, step)

    monkeypatch.setattr(DuckDBExecutor, "execute", record)
    mixed = service.calculate(_request(days[-1], count=5,
                                      calculations=(*existing, instance("bias"), instance("bbi"))))
    assert mixed.statistics.source_rows == baseline.statistics.source_rows == 24
    assert (mixed.times, mixed.calculations[:2]) == (baseline.times, baseline.calculations)
    assert executed.count("bias") == executed.count("bbi") == 4
    assert executed.count("rolling_mean") == 4 * 4
    several = service.calculate(_request(days[-1], count=1,
                                        calculations=tuple(instance("bias", period=n) for n in (6, 12, 24))))
    assert several.statistics.source_rows == 24
    assert [dict(series.parameters)["period"] for series in several.calculations] == [6, 12, 24]


@pytest.mark.parametrize("name", ["bias", "bbi"])
def test_bias_and_bbi_only_accept_stock_daily_and_respect_existing_limits(tmp_path, name):
    days = _write_daily_lake(tmp_path, tuple(range(10, 33)))
    config = _config(tmp_path)
    description = describe_calculation(create_builtin_registry(), name, config=config)
    assert set(description.source_capabilities) == {
        SourceCapability("stock", "day", "none", "stock_daily"),
        SourceCapability("stock", "day", "qfq", "stock_daily"),
    }
    service = _service(config)
    for kind, period, mode in (("index", "day", "none"), ("stock", "week", "qfq"), ("stock", "day", "hfq")):
        with pytest.raises(CalculationUnsupportedError):
            service.calculate(_request(days[-1], kind=kind, period=period, adjustment=mode,
                                       calculations=(instance(name),)))
    param = "period" if name == "bias" else "period1"
    with pytest.raises(RequestInvalidError):
        service.calculate(_request(days[-1], calculations=(instance(name, **{param: 0}),)))
    limited = _service(replace(config, max_input_rows=4))
    with pytest.raises(ResourceLimitError):
        limited.calculate(_request(days[-1], calculations=(instance(name),)))
