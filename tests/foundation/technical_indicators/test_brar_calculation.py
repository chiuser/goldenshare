"""BRAR keeps the two reference prices and four complete windows independent."""

from dataclasses import replace

import pyarrow as pa
import pyarrow.parquet as parquet
import pytest

from goldenshare_technical_indicators.calculation.indicators import create_builtin_registry
from goldenshare_technical_indicators.discovery import SourceCapability, describe_calculation
from goldenshare_technical_indicators.errors import CalculationUnsupportedError, RequestInvalidError, ResourceLimitError
from goldenshare_technical_indicators.executor import DuckDBExecutor
from src.foundation.clients.local_lake.technical_indicator_price_source import LakeTechnicalIndicatorPriceSource
from test_cci_calculation import write_hlcv
from test_nine_turn_calculation import _config, _request, _service
from test_registry_dependencies import instance


def write_ohlc(root, bars):
    days = write_hlcv(root, tuple((high, low, close, 10.0) for _, high, low, close in bars))
    for i, (day, (opening, _, _, _)) in enumerate(zip(days, bars, strict=True)):
        partition = root / f"silver/quote/stock_daily/trade_date={day}/part-000.parquet"
        table = parquet.ParquetFile(partition).read()
        scale = 2 if i < len(days) // 2 else 1
        table = table.set_column(table.schema.get_field_index("open"), "open",
                                 pa.array([opening * scale], type=pa.float64()))
        parquet.write_table(table, partition)
    return days


@pytest.mark.parametrize("batch_rows", [1, 2, 7])
def test_brar_independent_first_rows_zero_denominators_and_gaps(tmp_path, batch_rows):
    # Fifth expansion plan §6, followed by a gap down and a gap up.
    days = write_ohlc(tmp_path, ((10, 12, 8, 10), (11, 13, 10, 12), (12, 13, 11, 12),
                                (12, 12, 9, 10), (9, 12, 9, 10), (5, 7, 4, 6), (9, 10, 8, 9)))
    result = _service(_config(tmp_path, batch_rows=batch_rows)).calculate(_request(
        days[-1], count=7, calculations=(instance("brar", period=2), instance("brar", period=1)),
    ))
    assert result.times == days
    assert dict(result.calculations[0].fields) == {
        "ar": (None, pytest.approx(400 / 3), 150, 25, 100, 500, 150),
        "br": (None, None, 400, 25, 50, pytest.approx(200 / 7), pytest.approx(200 / 3)),
    }
    assert dict(result.calculations[1].fields) == {
        "ar": (100, 200, 100, 0, None, 200, 100),
        "br": (None, None, 100, 0, 200, 0, None),
    }


def test_brar_default_history_short_listing_and_input_limit(tmp_path):
    days = write_ohlc(tmp_path, ((19, 20, 16, 18),) * 30)
    config = _config(tmp_path)
    service = _service(config)
    calculations = (instance("brar"),)
    default = service.calculate(_request(days[-1], count=2, calculations=calculations))
    assert default.statistics.source_rows == 28 and default.source.read_start == days[-28]
    assert dict(default.calculations[0].parameters) == {"period": 26}
    assert dict(default.calculations[0].fields) == {"ar": (pytest.approx(100 / 3),) * 2, "br": (100,) * 2}

    short = _request(days[25], count=2, calculations=calculations)
    at_origin = service.calculate(short)
    assert at_origin.statistics.source_rows == 26 and at_origin.times == days[24:26]
    assert dict(at_origin.calculations[0].fields) == {"ar": (None, pytest.approx(100 / 3)), "br": (None, None)}
    with pytest.raises(ResourceLimitError):
        _service(replace(config, max_input_rows=4)).calculate(short)


def test_brar_shares_close_lag_with_momentum_and_binds_four_distinct_inputs(tmp_path, monkeypatch):
    days = write_ohlc(tmp_path, tuple((c, c + 2, c - 2, c) for c in range(20, 28)))
    service = _service(_config(tmp_path, batch_rows=2))
    momentum = tuple(instance(name, period=1, signal=1) for name in ("roc", "mtm"))
    request = _request(days[-1], count=6, calculations=momentum)
    baseline = service.calculate(request)
    executed = []
    execute = DuckDBExecutor.execute

    def record(executor, step):
        executed.append(step)
        return execute(executor, step)

    monkeypatch.setattr(DuckDBExecutor, "execute", record)
    result = service.calculate(replace(request, calculations=(*momentum, instance("brar", period=2))))
    assert result.statistics.source_rows == 8
    assert result.times == baseline.times and result.calculations[:2] == baseline.calculations
    assert dict(result.calculations[2].fields) == {"ar": (100,) * 6, "br": (300,) * 6}
    step_names = [step.name for step in executed]
    assert step_names.count("close_lag") == step_names.count("brar_movement") == 4
    windows = [step.sql for step in executed if step.name == "window_input"]
    for column in ("ar_up", "ar_down", "br_up", "br_down"):
        assert sum(f'SELECT seq,"{column}" AS value' in statement for statement in windows) == 4


def test_brar_discovery_and_rejection_before_reading(tmp_path, monkeypatch):
    day = write_ohlc(tmp_path, ((10, 12, 8, 10),))[-1]
    config = _config(tmp_path)
    description = describe_calculation(create_builtin_registry(), "brar", config=config)
    assert set(description.source_capabilities) == {
        SourceCapability("stock", "day", "none", "stock_daily"),
        SourceCapability("stock", "day", "qfq", "stock_daily"),
    }
    assert [(field.name, field.sql_type, field.nullable) for field in description.definition.output_fields] == [
        ("ar", "DOUBLE", True), ("br", "DOUBLE", True),
    ]
    service = _service(config)

    def unexpected_read(*args, **kwargs):
        pytest.fail("An invalid indicator request must be rejected before opening the source")

    monkeypatch.setattr(LakeTechnicalIndicatorPriceSource, "create_locator", unexpected_read)
    for kind, period, mode in (("index", "day", "none"), ("stock", "week", "qfq"), ("stock", "day", "hfq")):
        with pytest.raises(CalculationUnsupportedError):
            service.calculate(_request(day, kind=kind, period=period, adjustment=mode,
                                       calculations=(instance("brar"),)))
    with pytest.raises(RequestInvalidError):
        service.calculate(_request(day, calculations=(instance("brar", period=0),)))
    with pytest.raises(CalculationUnsupportedError):
        service.calculate(_request(day, calculations=(instance("brar_movement"),)))
