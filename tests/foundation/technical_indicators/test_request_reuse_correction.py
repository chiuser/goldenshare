"""Real DuckDB input-session reuse, with literal Arrow input and delivery faults."""

from contextlib import contextmanager
from dataclasses import replace
from datetime import date, datetime, timedelta
from time import monotonic
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pyarrow as pa
import pytest

from src.foundation.config.settings import Settings, technical_indicator_config_from_settings
from goldenshare_technical_indicators import CalculationRequest
from goldenshare_technical_indicators.calculation.engine import CalculationEngine
from goldenshare_technical_indicators.calculation.indicators import create_builtin_registry
from goldenshare_technical_indicators.errors import SourceContractError
from goldenshare_technical_indicators.executor import DuckDBExecutor
from goldenshare_technical_indicators.service import connect_private_memory_instance
from goldenshare_technical_indicators.sources.contracts import (
    DatasetReadTarget, PriceReadSelection, ReadRequirement, SourceBatch, SourceDescription,
)
from goldenshare_technical_indicators.sources.read_context import SourceReadContext
from goldenshare_technical_indicators.sources.session import PriceInputSession


_DAY = date(2026, 1, 2)
_MINUTE_SCHEMA = pa.schema([
    ("ts_code", pa.string()), ("freq", pa.int32()), ("trade_date", pa.date32()),
    ("trade_time", pa.timestamp("us")),
    *((name, pa.float64()) for name in ("open", "high", "low", "close", "vol", "amount")),
    ("exchange", pa.string()), ("vwap", pa.float64()),
])

class _Control:
    clock = staticmethod(monotonic)

    def __init__(self, config):
        self.config = config
        self.arrived_at = monotonic()
        self.cleanup_ready = False

    def check_active(self):
        pass

    def _note_sql_returned(self):
        pass


def _config(root, **changes):
    return replace(technical_indicator_config_from_settings(
                       Settings(_env_file=None, GOLDENSHARE_LAKE_ROOT=str(root)), data_location="dg",
                   ), **changes)


@contextmanager
def _opened(config):
    control = _Control(config)
    connection = connect_private_memory_instance(config)
    executor = DuckDBExecutor(connection, control)
    try:
        yield connection, executor, control
    finally:
        control.cleanup_ready = True
        for name in tuple(executor._live_arrow):
            executor.cleanup_unregister(name)
        for name in tuple(executor._live_tables):
            executor.cleanup_drop(name)
        connection.close()


def _requirement(history):
    return ReadRequirement(
        target=DatasetReadTarget("major_index_mins_1m", "dg", {}), ts_code="000001.SH", period="1m",
        end=datetime(2026, 1, 2, 9, 36, tzinfo=ZoneInfo("Asia/Shanghai")), history=history,
        batch_rows=2, target_adjustment="none", latest_rows=3,
    )


def _minute_rows(count):
    return [dict(ts_code="000001.SH", freq=1, trade_date=_DAY,
        trade_time=datetime(2026, 1, 2, 9, 31) + timedelta(minutes=i),
        open=float(i + 1), high=float(i + 1), low=float(i + 1), close=float(i + 1),
        vol=10.0, amount=100.0, exchange="SSE", vwap=float(i + 1)) for i in range(count)]


class _MemorySource:
    """Only the first check isolates source location; standard input/SQL stay real."""

    def __init__(self, delivered):
        self.columns = pa.RecordBatch.from_pylist(_minute_rows(delivered), schema=_MINUTE_SCHEMA)
        self.offset = self.eof_calls = 0

    def create_locator(self, executor, requirement, *, read_context):
        times = tuple(datetime(2026, 1, 2, 9, 31, tzinfo=ZoneInfo("Asia/Shanghai"))
                      + timedelta(minutes=i) for i in range(6))
        description = SourceDescription(
            "literal_standard_minutes", "1", "none", None, None, None, "index_point", "share", "CNY",
            "Asia/Shanghai", "trade_time", "literal_origin", None, False, (("none", "none"),), False,
            PriceReadSelection(times[3], times[5], times[0], times[5], 3, 3, True, ()),
            source_projection=("trade_date", "trade_time", "close"),
            standard_projection=(("trade_date", 'CAST(b.trade_date AS DATE)'),
                                 ("trade_time", 'CAST(b.trade_time AS TIMESTAMP)'),
                                 ("close", 'CAST(b.close AS DOUBLE)')),
        )
        return SimpleNamespace(describe=lambda: description, close=lambda: None)

    def open(self, executor, description, requirement, *, read_context):
        source = self

        class Stream:
            def next_batch(self, max_rows):
                if source.offset == source.columns.num_rows:
                    source.eof_calls += 1
                    return None
                chunk = source.columns.slice(source.offset, max_rows)
                first = source.offset + 1
                source.offset += chunk.num_rows
                read_context.record_price_rows(chunk.num_rows)
                return SourceBatch(chunk, first, source.offset, chunk.num_rows, chunk.num_rows, 0, 0)

            def release_current_batch(self):
                pass

            def close(self):
                pass

        return Stream()


def test_reuses_tables_and_only_retains_intermediate_history(tmp_path):
    """Six literal closes, MA4: first valid outputs are 2.5, 3.5 and 4.5."""
    config = _config(tmp_path, batch_rows=2)
    request = CalculationRequest(
        security_type="index", ts_code="000001.SH", period="1m", adjustment="none",
        end=datetime(2026, 1, 2, 9, 36, tzinfo=ZoneInfo("Asia/Shanghai")), latest_rows=3,
        calculations=({"calculation_id": "ma", "parameters": {"period": 4}},),
    )
    with _opened(config) as (connection, executor, control):
        registry = create_builtin_registry()
        plan = registry.expand_dependencies(request)
        engine = CalculationEngine(executor, plan)
        engine.prepare()
        history = engine.resolve_history_requirement(config.max_input_rows)
        source = _MemorySource(6)
        context = SourceReadContext(config)
        inputs = PriceInputSession(executor, source, _requirement(history),
                                   read_context=context)
        observed = []
        scalar = executor.scalar

        def observe(sql, bindings=()):
            observed.append(sql)
            return scalar(sql, bindings)

        executor.scalar = observe
        try:
            inputs.prepare()
            for index in range(3):
                batch = inputs.next_batch()
                assert batch.new_row_count == 2
                engine.consume(batch)
                output = engine.output_for(batch).instances[0][1]
                values = connection.execute(
                    f'SELECT value FROM "{output.table_name}" ORDER BY seq').fetchall()
                if index == 1:
                    assert values == [(None,), (2.5,)]
                elif index == 2:
                    assert values == [(3.5,), (4.5,)]
                inputs.retain_required_history()
                engine.release_batch_tables()
                inputs.finish_batch()
            assert inputs.next_batch() is None
            assert source.eof_calls == 1
            assert context.source_rows == 6
            assert sum(s.step_name == "retain_input_history" for s in executor.statistics) == 2
            assert sum(s.step_name == "input_window" for s in executor.statistics) == 2
            assert sum(s.step_name == "rename_table" for s in executor.statistics) == 6
            assert len([sql for sql in observed if "FROM ti_raw_new" in sql]) == 3
            assert all("count(" not in sql.lower() for sql in observed if "FROM ti_raw_new" in sql)
            assert "ti_history" not in inputs._tables
        finally:
            control.cleanup_ready = True
            engine.close()
            inputs.close()
            context.clear_request_metadata()

    # Two existing delivery faults: early EOF and an extra batch after the six
    # selected rows. Both use the same six-position source contract.
    for delivered in (4, 8):
        with _opened(config) as (_, executor, control):
            context = SourceReadContext(config)
            inputs = PriceInputSession(executor, _MemorySource(delivered),
                _requirement(history),
                read_context=context)
            try:
                inputs.prepare()
                with pytest.raises(SourceContractError) as caught:
                    while (batch := inputs.next_batch()) is not None:
                        inputs.retain_required_history()
                        inputs.finish_batch()
                assert caught.value.reason == "selection_count_mismatch"
            finally:
                control.cleanup_ready = True
                inputs.close()
                context.clear_request_metadata()
