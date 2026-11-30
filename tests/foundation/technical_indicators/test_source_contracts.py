"""Delivery and ownership of retained Arrow batches at the DG source boundary."""

from dataclasses import replace
from datetime import datetime
from time import monotonic
from zoneinfo import ZoneInfo

import pyarrow as pa
import pytest

from goldenshare_technical_indicators.calculation.history import HistoryRequirement
from goldenshare_technical_indicators.errors import (
    CalculationCancelledError, ResourceCleanupError, ResourceLimitError, SourceContractError,
)
from goldenshare_technical_indicators.execution_control import ExecutionControl
from goldenshare_technical_indicators.sources.contracts import DatasetReadTarget, ReadRequirement
from goldenshare_technical_indicators.sources.read_context import SourceReadContext
from src.foundation.clients.local_lake.technical_indicator_price_source import _LakePriceStream
from src.foundation.config.settings import Settings, technical_indicator_config_from_settings


@pytest.fixture
def retained_stream(tmp_path):
    config = technical_indicator_config_from_settings(
        Settings(_env_file=None, GOLDENSHARE_LAKE_ROOT=str(tmp_path)), data_location="dg",
    )
    control = ExecutionControl(arrived_at=monotonic(), config=config)
    context = SourceReadContext(config)
    context.retained_price_batches = tuple(
        pa.record_batch([pa.array(values, type=pa.float64())], names=["close"])
        for values in ([10, 11], [], [12, 13], [14])
    )
    requirement = ReadRequirement(
        target=DatasetReadTarget("major_index_mins_1m", "dg", {}), ts_code="000001.SH",
        period="1m", end=datetime(2026, 1, 5, 10, tzinfo=ZoneInfo("Asia/Shanghai")),
        history=HistoryRequirement(frozenset({"close"}), 0, None, True, (), "Literal prices"),
        batch_rows=3, target_adjustment="none", latest_rows=5,
    )
    stream = _LakePriceStream(requirement, control, context)
    try:
        yield stream, context, control
    finally:
        stream.close()


def test_delivery_combines_batches_without_recharging_pending_rows(retained_stream):
    stream, context, _ = retained_stream
    first = stream.next_batch(3)
    assert first.columns.column("close").to_pylist() == [10, 11, 12]
    assert (first.source_first_position, first.source_last_position) == (1, 3)
    assert context.source_rows == 4
    with pytest.raises(SourceContractError, match="released"):
        stream.next_batch(3)
    stream.release_current_batch()
    second = stream.next_batch(3)
    assert second.columns.column("close").to_pylist() == [13, 14]
    assert (second.source_first_position, second.source_last_position) == (4, 5)
    assert context.source_rows == 5
    stream.release_current_batch()
    assert stream.next_batch(3) is None
    assert stream.next_batch(3) is None
    stream.close()
    with pytest.raises(SourceContractError, match="closed"):
        stream.next_batch(3)


def test_pending_batch_cancel_releases_stream(retained_stream):
    stream, context, control = retained_stream
    assert stream.next_batch(3).selected_rows == 3
    stream.release_current_batch()
    assert stream._pending_batch.num_rows == 1
    control.request_stop("cancel")
    with pytest.raises(CalculationCancelledError):
        stream.next_batch(3)
    assert context.source_rows == 4
    assert stream._current_batch is stream._pending_batch is stream._reader is None


def test_input_limit_rejects_before_copy_or_delivery(retained_stream, monkeypatch):
    stream, context, _ = retained_stream
    context.config = replace(context.config, max_input_rows=1)
    monkeypatch.setattr(pa, "concat_arrays", lambda *args: pytest.fail("Oversized batch copied"))
    with pytest.raises(ResourceLimitError, match="max_input_rows"):
        stream.next_batch(3)
    assert stream._delivered == 0
    assert stream._current_batch is stream._pending_batch is stream._reader is None


@pytest.mark.parametrize(
    "operation,fault,expected",
    [("concat_arrays", MemoryError, ResourceLimitError), ("concat_batches", pa.ArrowInvalid, SourceContractError)],
)
def test_assembly_failure_releases_batches(retained_stream, monkeypatch, operation, fault, expected):
    stream, _, _ = retained_stream

    def fail(*args):
        raise fault("Injected Arrow failure")

    monkeypatch.setattr(pa, operation, fail)
    with pytest.raises(expected) as caught:
        stream.next_batch(3)
    assert isinstance(caught.value.__cause__, fault)
    assert stream._delivered == 0
    assert stream._current_batch is stream._pending_batch is stream._reader is None


def test_close_failure_retains_reader_for_final_cleanup(retained_stream):
    stream, _, _ = retained_stream
    actual = stream._reader
    attempts = []

    class FailingReader:
        def close(self):
            attempts.append("close")
            if len(attempts) == 1:
                raise OSError("Injected close failure")
            actual.close()

    stream._reader = reader = FailingReader()
    with pytest.raises(ResourceCleanupError):
        stream.close()
    assert stream._reader is reader
    stream.close()
    stream.close()
    assert stream._reader is None and stream._closed
    assert attempts == ["close", "close"]
