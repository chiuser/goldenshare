"""Stock daily contracts with real Parquet reads and independently computed values."""

from collections import Counter
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import replace
from datetime import date, datetime, timezone
from pathlib import Path
from time import monotonic

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from goldenshare_technical_indicators import CalculationRequest
from goldenshare_technical_indicators.calculation.engine import CalculationEngine
from goldenshare_technical_indicators.calculation.indicators import create_builtin_registry
from goldenshare_technical_indicators.configuration.datasets import DATASET_LOCATIONS
from goldenshare_technical_indicators.errors import (
    CalculationCancelledError, ResourceLimitError, SourceContractError, SourceReadError, SourceUnsupportedError,
)
from goldenshare_technical_indicators.execution_control import ExecutionControl
from goldenshare_technical_indicators.request_parser import CalculationRequestParser
from goldenshare_technical_indicators.service import TechnicalIndicatorService
from goldenshare_technical_indicators.sources.read_context import SourceReadContext
from src.foundation.clients.local_lake.technical_indicator_price_source import (
    LakeTechnicalIndicatorPriceSource,
)
from src.foundation.clients.local_lake.technical_indicator_price_locator import LakePriceLocator
from src.foundation.config.settings import Settings, technical_indicator_config_from_settings


CODE = "600519.SH"
FRI, SAT, SUN, MON, TUE = (date(2026, 11, day) for day in range(13, 18))
PRICE = {"calculation_id": "price", "parameters": {}}
MA2 = {"calculation_id": "ma", "parameters": {"period": 2}}


def _write(root, relative_path, schema, rows):
    path = root / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist(rows, schema=pa.schema(schema)), path)


def _dg(root, prices):
    # Field names and physical DATE/Boolean/DOUBLE types from the formal DG
    # files for 2026-11-16/17. Four prices and quantities here are test values.
    for day, closes in prices.items():
        _write(root, f"silver/quote/stock_daily/trade_date={day}/part-000.parquet",
               [("ts_code", pa.string()), ("trade_date", pa.date32()),
                *((column, pa.float64()) for column in ("open", "high", "low", "close", "vol", "amount"))],
               [dict(ts_code=CODE, trade_date=day, open=close-1, high=close+1, low=close-2, close=close,
                     vol=12.25, amount=36.125) for close in closes])


@contextmanager
def _read(root, last, *, max_output=2, batch_rows=1, calculations=(PRICE,), latest_rows=2):
    locations = deepcopy(DATASET_LOCATIONS)
    locations["stock_daily"]["dg"]["enabled_adjustments"] = ("none",)
    config = technical_indicator_config_from_settings(Settings(
        _env_file=None, GOLDENSHARE_LAKE_ROOT=str(root), TECHNICAL_INDICATOR_BATCH_ROWS=batch_rows,
        TECHNICAL_INDICATOR_MAX_OUTPUT_ROWS=max_output,
    ), data_location="dg", dataset_locations=locations)
    control = ExecutionControl(arrived_at=monotonic(), config=config)
    source = LakeTechnicalIndicatorPriceSource(config)
    registry = create_builtin_registry()
    service = TechnicalIndicatorService(config=config, source=source, registry=registry)
    request = CalculationRequest(
        security_type="stock", ts_code=CODE, period="day", adjustment="none",
        end=datetime.combine(last, datetime.min.time(), tzinfo=timezone.utc),
        calculations=calculations,
        latest_rows=latest_rows,
    )
    prepared = CalculationRequestParser(config, registry).parse(request)
    read_context = SourceReadContext(config)
    connection, executor = service._open_execution(control)
    engine = CalculationEngine(executor, prepared.plan)
    session = None
    try:
        session = service._build_input_session(prepared, engine, executor, read_context)
        session.prepare()
        yield session, connection, read_context, control
    finally:
        assert not service._close_execution(control, connection, engine=engine, inputs=session)
        assert control.resources_released_at is not None


def _windows(session, connection):
    windows = []
    while session.next_batch() is not None:
        windows.append(connection.execute(
            "SELECT trade_date, period_start, period_end, source_as_of, close, volume, amount "
            "FROM ti_price_window ORDER BY seq"
        ).fetchall())
        session.retain_required_history()
        session.finish_batch()
    return windows


def test_shared_input_units_and_prewarm_with_two_target_rows_at_the_limit(tmp_path):
    _dg(tmp_path, {FRI: [10], MON: [20], TUE: [30]})
    with _read(tmp_path, TUE, calculations=(PRICE, MA2)) as (session, connection, context, _):
        resolved = session.resolved_description()
        assert (resolved.selection.target_rows, resolved.selection.preceding_rows) == (2, 1)
        assert (resolved.volume_unit, resolved.amount_unit) == ("share", "CNY")
        assert _windows(session, connection) == [
            [(FRI, FRI, FRI, FRI, 10, 1225, 36125)],
            [(FRI, FRI, FRI, FRI, 10, 1225, 36125), (MON, MON, MON, MON, 20, 1225, 36125)],
            [(MON, MON, MON, MON, 20, 1225, 36125), (TUE, TUE, TUE, TUE, 30, 1225, 36125)],
        ]
        assert context.source_rows == 3
    with pytest.raises(ResourceLimitError, match="max_output_rows"):
        with _read(tmp_path, TUE, latest_rows=3):
            pytest.fail("Excess target rows must never be truncated")


def test_dg_stock_daily_reads_each_price_file_once_without_lifecycle_facts(tmp_path, monkeypatch):
    _dg(tmp_path, {FRI: [10], MON: [20], TUE: [30]})
    reads = Counter()
    read_rows = LakePriceLocator._read_rows

    def observe(locator, sql, bindings, **kwargs):
        if "read_parquet" in sql:
            reads.update(map(Path, bindings[0]))
        return read_rows(locator, sql, bindings, **kwargs)

    def reject_auxiliary_facts(*args, **kwargs):
        pytest.fail("DG stock daily must use available prices without rereading lifecycle or suspension facts")

    monkeypatch.setattr(LakePriceLocator, "_read_rows", observe)
    monkeypatch.setattr(LakeTechnicalIndicatorPriceSource, "_fact_rows", reject_auxiliary_facts)
    with _read(tmp_path, TUE, calculations=(PRICE, MA2)) as (session, connection, context, _):
        assert [window[-1][4] for window in _windows(session, connection)] == [10, 20, 30]
        assert context.source_rows == 3
    assert reads == {tmp_path / f"silver/quote/stock_daily/trade_date={day}/part-000.parquet": 1
                     for day in (FRI, MON, TUE)}


def test_dg_stock_daily_rejects_an_invalid_selected_price(tmp_path):
    _dg(tmp_path, {MON: [20]})
    path = tmp_path / f"silver/quote/stock_daily/trade_date={MON}/part-000.parquet"
    original = pq.read_table(path, partitioning=None)
    close_column = original.schema.get_field_index("close")
    malformed = original.set_column(close_column, "close", pa.array(["invalid"]))
    pq.write_table(malformed, path)
    with pytest.raises(SourceReadError):
        with _read(tmp_path, MON, latest_rows=1):
            pytest.fail("A malformed price cannot be delivered")


def test_no_target_stops_before_opening_price_stream(tmp_path, monkeypatch):
    _dg(tmp_path, {FRI: [10]})
    (tmp_path / f"silver/quote/stock_daily/trade_date={FRI}/part-000.parquet").write_bytes(b"bad footer")

    def unexpected_stream(*args, **kwargs):
        pytest.fail("Missing targets must stop before opening the price stream")

    monkeypatch.setattr(LakeTechnicalIndicatorPriceSource, "open", unexpected_stream)
    with pytest.raises(SourceReadError, match="读取数据失败") as error:
        with _read(tmp_path, date(2026, 11, 12), latest_rows=1):
            pytest.fail("An empty source range should be reported")
    assert error.value.detail == "数据缺失"


def test_partial_history_is_returned_and_duplicate_delivery_fails(tmp_path):
    _dg(tmp_path, {FRI: [10], TUE: [30]})
    with _read(tmp_path, TUE, latest_rows=3, max_output=3) as (session, connection, _, _):
        assert [window[-1][0] for window in _windows(session, connection)] == [FRI, TUE]

    _dg(tmp_path, {TUE: [30, 31]})
    with pytest.raises(SourceContractError):
        with _read(tmp_path, TUE, batch_rows=2) as (session, connection, _, _):
            _windows(session, connection)


def test_incomplete_delivery_and_io_error_are_distinct(tmp_path, monkeypatch):
    _dg(tmp_path, {MON: [20], TUE: [30]})
    with _read(tmp_path, TUE) as (session, connection, _, _):
        with monkeypatch.context() as patch:
            patch.setattr(session._stream, "next_batch", lambda limit: None)
            with pytest.raises(SourceContractError) as error:
                _windows(session, connection)
    assert (error.value.reason, error.value.expected_count, error.value.actual_count) == (
        "selection_count_mismatch", 2, 0)
    malformed = tmp_path / f"silver/quote/stock_daily/trade_date={MON}/part-000.parquet"
    malformed.write_bytes(b"bad footer")
    with pytest.raises(SourceReadError, match="daily price batch") as error:
        with _read(tmp_path, TUE):
            pytest.fail("An unreadable price file must not be treated as an empty page")
    assert error.value.detail is None


def test_cancelled_request_releases_input_and_restarts_from_the_beginning(tmp_path):
    _dg(tmp_path, {MON: [20], TUE: [30]})
    with pytest.raises(CalculationCancelledError):
        with _read(tmp_path, TUE) as (session, _, _, control):
            assert session.next_batch().new_last_seq == 1
            control.request_stop("cancel")
            session.executor.control.check_active()
    with _read(tmp_path, TUE) as (session, connection, _, _):
        assert [window[-1][0] for window in _windows(session, connection)] == [MON, TUE]


def test_cancelled_daily_batch_restarts_from_the_same_cutoff(tmp_path, monkeypatch):
    _dg(tmp_path, {FRI: [10], MON: [20], TUE: [30]})
    read_recent = LakePriceLocator._read_recent_daily_batch

    def cancel_after_read(locator, paths, columns):
        rows = read_recent(locator, paths, columns)
        assert [row[0] for row in rows] == [TUE]
        locator.control.request_stop("cancel")
        return rows

    with monkeypatch.context() as patch:
        patch.setattr(LakePriceLocator, "_read_recent_daily_batch", cancel_after_read)
        with pytest.raises(CalculationCancelledError):
            with _read(tmp_path, TUE):
                pytest.fail("A cancelled read must not hand off input")
    with _read(tmp_path, TUE) as (session, connection, context, _):
        assert [window[-1][0] for window in _windows(session, connection)] == [MON, TUE]
        assert context.source_rows == 2


def test_dg_reader_rejects_a_prod_target_before_checking_its_path(tmp_path, monkeypatch):
    _dg(tmp_path, {MON: [20]})
    with _read(tmp_path, MON, latest_rows=1) as (session, _, context, _):
        prod = replace(session.requirement.target, backend="prod_pg")
        wrong_backend = replace(session.requirement, target=prod)

        def unexpected_root():
            pytest.fail("The DG reader must reject a Prod instruction before accessing any path")

        monkeypatch.setattr(session.source, "_root", unexpected_root)
        locator = session.source.create_locator(session.executor, wrong_backend, read_context=context)
        with pytest.raises(SourceUnsupportedError):
            locator.describe()
        locator.close()
