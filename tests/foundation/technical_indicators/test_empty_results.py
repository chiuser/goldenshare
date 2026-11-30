"""An empty selected page has no price stream or calculation result."""

from datetime import date, timedelta

import pytest

from d3_support import assert_closed, d3_data as d3_data, d3_files as d3_files, request


@pytest.mark.parametrize("period", ("1m", "day"))
def test_cutoff_before_source_origin_does_not_read_price_history(d3_data, period):
    end = d3_data.times[0] - timedelta(minutes=1) if period == "1m" else date(2026, 1, 4)
    selected = request(({"calculation_id": "macd", "parameters": {}},), period=period, end=end)
    page, service, source = d3_data.run(selected, real=True, with_source=True)
    assert page.result is None
    assert page.selection.target_rows == page.selection.preceding_rows == 0
    assert page.selection.read_start is page.selection.read_end is None
    assert source.open_calls == 0 and source.batches == []
    assert_closed(service)
