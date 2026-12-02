"""Directional movement, DI/DX, and ADX against independent examples."""

from dataclasses import replace
from time import monotonic

import pyarrow as pa
import pyarrow.parquet as parquet
import pytest

from goldenshare_technical_indicators.calculation.indicators import atr, create_builtin_registry, dmi, true_range, wilder
from goldenshare_technical_indicators.calculation.registry import CalculationRegistry
from goldenshare_technical_indicators.errors import CalculationCancelledError, CalculationUnsupportedError
from goldenshare_technical_indicators.execution_control import ExecutionControl
from goldenshare_technical_indicators.executor import DuckDBExecutor
from goldenshare_technical_indicators.service import TechnicalIndicatorService
from src.foundation.clients.local_lake.technical_indicator_price_source import LakeTechnicalIndicatorPriceSource
from test_nine_turn_calculation import _config, _request, _service, _write_daily_lake
from test_registry_dependencies import instance


@pytest.fixture
def directional_prices(tmp_path):
    closes = (10, 10, 10, 15, 11)
    dates = _write_daily_lake(tmp_path, closes)
    high_low = ((12, 8), (13, 7), (12, 8), (16, 15), (12, 11))
    for i, (day, (high, low)) in enumerate(zip(dates, high_low, strict=True)):
        path = tmp_path / f"silver/quote/stock_daily/trade_date={day}/part-000.parquet"
        table = parquet.ParquetFile(path).read()
        for name, value in (("high", high), ("low", low)):
            raw = float(value * (2 if i < 2 else 1))
            table = table.set_column(table.schema.get_field_index(name), name, pa.array([raw]))
        parquet.write_table(table, path)
    return dates


def test_di_and_dx_use_directional_winner_and_shared_atr(tmp_path, directional_prices):
    config = _config(tmp_path, batch_rows=2)
    # Expose only the actual internal DI/DX node in this test while preserving
    # its real dependencies and running through the library's normal batches.
    registry = CalculationRegistry()
    for definition, calculation in (
        (true_range.DEFINITION, true_range.TrueRangeCalculation),
        (wilder.DEFINITION, wilder.WilderSeriesCalculation),
        (atr.DEFINITION, atr.ATRCalculation),
        (dmi.MOVEMENT_DEFINITION, dmi.DirectionalMovementCalculation),
        (replace(dmi.INDEX_DEFINITION, public=True), dmi.DirectionalIndexCalculation),
    ):
        registry.register(definition, calculation)
    registry.freeze()
    service = TechnicalIndicatorService(source=LakeTechnicalIndicatorPriceSource(config), registry=registry, config=config)
    result = service.calculate(_request(directional_prices[-1], count=5,
        calculations=(instance("directional_index", period=2),)))
    fields = dict(result.calculations[0].fields)
    # Match the first two valid TRs 6,4 with directional ties/inside moves.
    # The next two TRs are 6,4 and the winning moves are +4 and -4.
    for name, expected in (
        ("plus_di", (0, 200/5.5, 100/4.75)),
        ("minus_di", (0, 0, 200/4.75)),
        ("dx", (0, 100, 100/3)),
    ):
        assert fields[name][:2] == (None, None)
        assert fields[name][2:] == pytest.approx(expected)


@pytest.mark.parametrize("batch_rows", [1, 2, 8])
def test_adx_seeds_from_dx_and_retains_di_first_values(tmp_path, directional_prices, batch_rows):
    result = _service(_config(tmp_path, batch_rows=batch_rows)).calculate(_request(directional_prices[-1], count=5,
        calculations=(instance("dmi", di_period=2, adx_period=2), instance("dmi", di_period=1, adx_period=1))))
    assert result.times == directional_prices
    fields = dict(result.calculations[0].fields)
    assert tuple(fields) == ("plus_di", "minus_di", "adx")
    assert fields["plus_di"][:2] == fields["minus_di"][:2] == (None, None)
    assert fields["plus_di"][2:] == pytest.approx((0, 200/5.5, 100/4.75))
    assert fields["minus_di"][2:] == pytest.approx((0, 0, 200/4.75))
    assert fields["adx"][:3] == (None, None, None)
    # DX is 0, 100, 100/3. The first ADX is 50, followed by the Wilder update.
    assert fields["adx"][3:] == pytest.approx((50, 125/3))
    single = dict(result.calculations[1].fields)
    assert single["plus_di"][1:] == pytest.approx((0, 0, 400/6, 0))
    assert single["minus_di"] == (None, 0, 0, 0, 100)
    assert single["adx"] == (None, 0, 0, 100, 100)


def test_dmi_combines_atr_history_and_shares_tr_and_width(tmp_path, monkeypatch):
    dates = _write_daily_lake(tmp_path, tuple(range(500, 904)))
    config = _config(tmp_path, batch_rows=512)
    service = _service(config)
    standalone = service.calculate(_request(dates[-1], calculations=(instance("dmi"),)))
    assert standalone.statistics.source_rows == 273
    assert dict(standalone.calculations[0].parameters) == {"di_period": 14, "adx_period": 14}
    for kind, period, adjustment in (("index", "day", "none"), ("stock", "week", "qfq")):
        with pytest.raises(CalculationUnsupportedError):
            service.calculate(_request(dates[-1], kind=kind, period=period, adjustment=adjustment,
                calculations=(instance("dmi"),)))
    mixed = service.calculate(_request(dates[-1], calculations=(instance("dmi", di_period=6),)))
    assert mixed.statistics.source_rows == 263
    request = _request(dates[-1], calculations=(
        instance("dmi"), instance("atr", period=14), instance("ktn", atr_period=14), instance("atr")))
    plan = create_builtin_registry().expand_dependencies(request)
    roots = [plan.nodes[i] for _, i in plan.instances]
    di = plan.nodes[roots[0].dependencies["di"]]
    assert di.dependencies["atr"] == roots[2].dependencies["atr"] == roots[1].node_index
    executed = []
    original = DuckDBExecutor.execute

    def record(executor, step):
        executed.append(step.name)
        return original(executor, step)

    monkeypatch.setattr(DuckDBExecutor, "execute", record)
    result = service.calculate(request)
    assert result.statistics.source_rows == 394
    assert executed.count("true_range") == 1
    assert executed.count("directional_index") == 1
    assert executed.count("wilder_segment") == 5
    assert dict(result.calculations[0].fields)["adx"] == pytest.approx((100,))


def test_dmi_long_flat_preserves_defined_zero_denominators(tmp_path):
    dates = _write_daily_lake(tmp_path, tuple(range(100, 111)) + (110,) * 114)
    service = _service(_config(tmp_path, batch_rows=41))
    dmi_calc = (instance("dmi", di_period=6, adx_period=6),)
    long = service.calculate(_request(dates[-1], count=len(dates), calculations=dmi_calc))
    finite = service.calculate(_request(dates[-1], count=1, calculations=dmi_calc))
    assert finite.statistics.source_rows == 112
    assert dict(finite.calculations[0].fields) == dict.fromkeys(("plus_di", "minus_di", "adx"), (0.0,))
    assert [values[-1] for _, values in long.calculations[0].fields] == pytest.approx((100, 0, 100))


def test_dmi_cancellation_releases_di_tables_and_retries(tmp_path, directional_prices, monkeypatch):
    config = _config(tmp_path, batch_rows=2)
    request = _request(directional_prices[-1], count=5, calculations=(instance("dmi", di_period=2, adx_period=2),))
    baseline = _service(config).calculate(request)
    control = ExecutionControl(arrived_at=monotonic(), config=config)
    execute = DuckDBExecutor.execute

    def cancel_after_di(executor, step):
        result = execute(executor, step)
        if step.name == "directional_index":
            control.request_stop("cancel")
        return result

    with monkeypatch.context() as patch:
        patch.setattr(DuckDBExecutor, "execute", cancel_after_di)
        with pytest.raises(CalculationCancelledError):
            _service(config, control=control).calculate(request)
    actual = _service(config).calculate(request)
    assert control.resources_released_at is not None
    assert (actual.times, actual.calculations) == (baseline.times, baseline.calculations)
