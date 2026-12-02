"""Keltner formulas and dependency reuse by the public calculation service."""

from decimal import Decimal
from time import monotonic

import pyarrow as pa
import pyarrow.parquet as parquet
import pytest

from goldenshare_technical_indicators.calculation.indicators import create_builtin_registry
from goldenshare_technical_indicators.errors import CalculationCancelledError, CalculationUnsupportedError
from goldenshare_technical_indicators.execution_control import ExecutionControl
from goldenshare_technical_indicators.executor import DuckDBExecutor
from test_nine_turn_calculation import _config, _request, _service, _write_daily_lake
from test_registry_dependencies import instance


@pytest.mark.parametrize("batch_rows", [1, 3, 5])
@pytest.mark.parametrize("multiplier", [0, 2])
def test_keltner_uses_typical_price_and_wilder_width(tmp_path, batch_rows, multiplier):
    closes = (101, 103, 107, 113, 123)
    dates = _write_daily_lake(tmp_path, closes)
    first_file = tmp_path / f"silver/quote/stock_daily/trade_date={dates[0]}/part-000.parquet"
    table = parquet.ParquetFile(first_file).read()
    for column, value in (("high", 208.0), ("low", 200.0)):
        table = table.set_column(table.schema.get_field_index(column), column, pa.array([value]))
    parquet.write_table(table, first_file)
    service = _service(_config(tmp_path, batch_rows=batch_rows))
    ktn = instance("ktn", ema_period=2, atr_period=3, multiplier=multiplier)
    result = service.calculate(_request(dates[-1], count=5, calculations=(ktn,)))
    assert result.times == dates
    actual = dict(result.calculations[0].fields)
    # Raw H=208,L=200,C=202 and factor 1/2 give TP=(104+100+101)/3.
    # The first bar has no TR, and all later bars have H=L=C.
    middle = [Decimal(305) / 3]
    for close in closes[1:]:
        middle.append(middle[-1] + (Decimal(close) - middle[-1]) * 2 / 3)
    assert actual["middle"] == pytest.approx(tuple(map(float, middle)))
    for name, sign in (("upper", 1), ("lower", -1)):
        assert actual[name][:3] == (None, None, None)
        expected = (float(middle[3]) + sign * multiplier * 4, float(middle[4]) + sign * multiplier * 6)
        assert actual[name][3:] == pytest.approx(expected)


def test_default_keltner_fetches_202_warmup_rows_and_shares_atr(tmp_path, monkeypatch):
    dates = _write_daily_lake(tmp_path, tuple(range(500, 904)))
    service = _service(_config(tmp_path, batch_rows=1024))
    ktn = instance("ktn")
    default = service.calculate(_request(dates[-1], calculations=(ktn,)))
    assert default.statistics.source_rows == 203
    assert dict(default.calculations[0].parameters) == {"ema_period": 20, "atr_period": 10, "multiplier": 2}

    request = _request(dates[-1], calculations=(ktn, instance("atr", period=10), instance("atr")))
    plan = create_builtin_registry().expand_dependencies(request)
    ktn_node, atr10_node, atr20_node = (plan.nodes[node] for _, node in plan.instances)
    assert ktn_node.dependencies["atr"] == atr10_node.node_index
    wilder10 = plan.nodes[atr10_node.dependencies["average"]]
    wilder20 = plan.nodes[atr20_node.dependencies["average"]]
    assert wilder10.node_index != wilder20.node_index
    assert wilder10.dependencies["_series"] == wilder20.dependencies["_series"]
    executed = []
    execute = DuckDBExecutor.execute

    def record(executor, step):
        executed.append(step.name)
        return execute(executor, step)

    monkeypatch.setattr(DuckDBExecutor, "execute", record)
    combined = service.calculate(request)
    assert combined.statistics.source_rows == 394
    assert executed.count("true_range") == 1
    assert executed.count("wilder_segment") == 2
    middle, upper, lower = (dict(combined.calculations[0].fields)[k][0] for k in ("middle", "upper", "lower"))
    width = dict(combined.calculations[1].fields)["value"][0]
    assert (upper - middle, middle - lower, width) == pytest.approx((2, 2, 1))
    with pytest.raises(CalculationUnsupportedError):
        service.calculate(_request(dates[-1], kind="index", adjustment="none", calculations=(ktn,)))


def test_keltner_cancellation_releases_derived_resources_and_retries(tmp_path, monkeypatch):
    dates = _write_daily_lake(tmp_path, tuple(range(30, 50)))
    config = _config(tmp_path, batch_rows=4)
    request = _request(dates[-1], count=20, calculations=(instance("ktn"),))
    baseline = _service(config).calculate(request)
    control = ExecutionControl(arrived_at=monotonic(), config=config)
    execute = DuckDBExecutor.execute

    def cancel_composition(executor, step):
        result = execute(executor, step)
        if step.name == "compose" and step.output_tables[0].startswith("ti_ktn_output"):
            control.request_stop("cancel")
        return result

    with monkeypatch.context() as patch:
        patch.setattr(DuckDBExecutor, "execute", cancel_composition)
        with pytest.raises(CalculationCancelledError):
            _service(config, control=control).calculate(request)
    assert control.resources_released_at is not None
    retried = _service(config).calculate(request)
    assert retried.times == baseline.times and retried.calculations == baseline.calculations
