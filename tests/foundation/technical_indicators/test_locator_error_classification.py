"""Classify DG metadata errors without turning a failed read into an empty page."""

from dataclasses import replace
from time import monotonic

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from goldenshare_technical_indicators.errors import (
    CalculationCancelledError, ResourceCleanupError, ResourceLimitError, SourceContractError, SourceReadError,
)
from goldenshare_technical_indicators.execution_control import ExecutionControl
from goldenshare_technical_indicators.sources.read_context import SourceReadContext
from src.foundation.clients.local_lake.technical_indicator_price_source import LakeTechnicalIndicatorPriceSource
from src.foundation.config.settings import Settings, technical_indicator_config_from_settings


@pytest.fixture
def source(tmp_path):
    config = technical_indicator_config_from_settings(
        Settings(_env_file=None, GOLDENSHARE_LAKE_ROOT=str(tmp_path)), data_location="dg",
    )
    control = ExecutionControl(arrived_at=monotonic(), config=config)
    path = tmp_path / "prices.parquet"
    pq.write_table(pa.table({"close": [10.0, 12.0]}), path)
    return LakeTechnicalIndicatorPriceSource(config), control, SourceReadContext(config), path


def test_missing_or_unreadable_metadata_is_a_read_error(source):
    reader, control, context, path = source
    for invalid in (path.with_name("missing.parquet"), path):
        if invalid == path:
            path.write_bytes(b"broken parquet footer")
        with pytest.raises(SourceReadError) as caught:
            reader._inspect(invalid, ("close",), (("close", "DOUBLE"),), control, context)
        assert caught.value.__cause__ is not None
        assert context.source_rows == 0


def test_metadata_preserves_schema_and_cancellation_errors(source):
    reader, control, context, path = source
    with pytest.raises(SourceContractError, match="schema"):
        reader._inspect(path, ("close",), (("close", "VARCHAR"),), control, context)
    control.request_stop("cancel")
    with pytest.raises(CalculationCancelledError):
        reader._inspect(path, ("close",), (("close", "DOUBLE"),), control, context)
    assert context.source_rows == 0


def test_projected_row_group_limit_is_checked_before_price_delivery(source):
    _, control, context, path = source
    limit = replace(context.config, max_projected_row_group_bytes=1)
    with pytest.raises(ResourceLimitError, match="Projected row group bytes"):
        LakeTechnicalIndicatorPriceSource(limit)._inspect(
            path, ("close",), (("close", "DOUBLE"),), control, context,
        )
    assert context.source_rows == 0


def test_metadata_memory_and_close_errors_are_distinct(source, monkeypatch):
    reader, control, context, path = source
    original = pq.ParquetFile
    attempts = []

    class Metadata:
        def __init__(self, filename):
            self.actual = original(filename)

        @property
        def schema_arrow(self):
            if not attempts:
                raise MemoryError("injected footer allocation failure")
            return self.actual.schema_arrow

        def __getattr__(self, name):
            return getattr(self.actual, name)

        def close(self):
            self.actual.close()
            attempts.append("close")
            raise OSError("injected footer close failure")

    monkeypatch.setattr(pq, "ParquetFile", Metadata)
    with pytest.raises(ResourceLimitError) as caught:
        reader._inspect(path, ("close",), (("close", "DOUBLE"),), control, context)
    assert isinstance(caught.value.__cause__, MemoryError)
    assert "OSError" in caught.value.__notes__[0]
    with pytest.raises(ResourceCleanupError) as caught:
        reader._inspect(path, ("close",), (("close", "DOUBLE"),), control, context)
    assert isinstance(caught.value.__cause__, OSError)
    assert attempts == ["close", "close"] and context.source_rows == 0
