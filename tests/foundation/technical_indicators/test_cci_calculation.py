"""Complete-window CCI and request-local derived history."""

from time import monotonic

import pyarrow as pa
import pyarrow.parquet as parquet
import pytest

from goldenshare_technical_indicators.errors import CalculationCancelledError, CalculationUnsupportedError
from goldenshare_technical_indicators.execution_control import ExecutionControl
from goldenshare_technical_indicators.executor import DuckDBExecutor
from goldenshare_technical_indicators.sources.read_context import SourceReadContext
from test_nine_turn_calculation import _config, _request, _service, _write_daily_lake
from test_registry_dependencies import instance


def write_hlcv(root, bars):
    """Extend the established DG daily fixture with explicit high, low and lots."""
    days = _write_daily_lake(root, tuple(close for _, _, close, _ in bars))
    for i, (day, (high, low, _, volume)) in enumerate(zip(days, bars, strict=True)):
        partition = root / f"silver/quote/stock_daily/trade_date={day}/part-000.parquet"
        table = parquet.ParquetFile(partition).read()
        scale = 2 if i < len(days) // 2 else 1
        for column, value in (("high", high * scale), ("low", low * scale), ("vol", volume)):
            table = table.set_column(table.schema.get_field_index(column), column, pa.array([value], type=pa.float64()))
        parquet.write_table(table, partition)
    return days


@pytest.mark.parametrize("batch_rows", [1, 2, 5, 12])
def test_cci_uses_one_mean_for_the_complete_typical_price_window(tmp_path, batch_rows):
    days = write_hlcv(tmp_path, ((14, 6, 10, 5), (15, 8, 10, 5), (17, 8, 11, 5),
                                 (9, 9, 9, 5), (9, 9, 9, 5), (9, 9, 9, 5)))
    service = _service(_config(tmp_path, batch_rows=batch_rows))
    result = service.calculate(_request(days[-1], count=6,
        calculations=(instance("cci", period=3), instance("cci", period=1))))
    assert result.times == days
    # Typical prices are 10,11,12,9,9,9, including cases with a different close.
    expected = dict(result.calculations[0].fields)["value"]
    assert expected[:2] == (None, None)
    assert expected[2:] == pytest.approx((100, -100, -50, 0))
    assert dict(result.calculations[1].fields)["value"] == (0.0,) * 6


def test_cci_default_reads_full_window_and_decimal_flat_price_is_zero(tmp_path):
    days = _write_daily_lake(tmp_path, (9.1,) * 18)
    service = _service(_config(tmp_path, batch_rows=2))
    result = service.calculate(_request(days[-1], calculations=(instance("cci"),)))
    assert result.statistics.source_rows == 14
    assert result.source.read_start == days[-14]
    assert dict(result.calculations[0].fields)["value"] == (0.0,)
    for kind, period, adjustment in (("index", "day", "none"), ("stock", "week", "qfq")):
        with pytest.raises(CalculationUnsupportedError):
            service.calculate(_request(days[-1], kind=kind, period=period, adjustment=adjustment,
                calculations=(instance("cci"),)))


def test_cci_cancellation_after_tail_releases_resources_and_retries(tmp_path, monkeypatch):
    days = _write_daily_lake(tmp_path, (10, 12, 10, 11, 15, 9))
    config = _config(tmp_path, batch_rows=2)
    request = _request(days[-1], count=6, calculations=(instance("cci", period=3),))
    baseline = _service(config).calculate(request)
    control = ExecutionControl(arrived_at=monotonic(), config=config)
    execute = DuckDBExecutor.execute
    record = SourceReadContext.record_price_rows
    delivered = []

    def cancel_after_tail(executor, step):
        result = execute(executor, step)
        if step.name == "retain_tail":
            control.request_stop("cancel")
        return result

    def count(ctx, rows, **kwargs):
        record(ctx, rows, **kwargs)
        delivered.append(rows)

    with monkeypatch.context() as patch:
        patch.setattr(DuckDBExecutor, "execute", cancel_after_tail)
        patch.setattr(SourceReadContext, "record_price_rows", count)
        with pytest.raises(CalculationCancelledError):
            _service(config, control=control).calculate(request)
    retried = _service(config).calculate(request)
    assert sum(delivered) == 2 and retried.statistics.source_rows == 6
    assert control.resources_released_at is not None
    assert (retried.times, retried.calculations) == (baseline.times, baseline.calculations)
