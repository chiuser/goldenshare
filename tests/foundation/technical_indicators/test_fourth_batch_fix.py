"""Run the historical multi-page and daily basis checks through current requests."""

from dataclasses import replace
from datetime import date, timedelta

import pytest

from d3_reference import DAILY_DATES
from d3_support import assert_closed, close_enough, d3_data as d3_data, d3_files as d3_files, request
from goldenshare_technical_indicators.errors import ResourceLimitError


MA20 = {"calculation_id": "ma", "parameters": {"period": 20}}
PRICE = {"calculation_id": "price", "parameters": {}}


def test_1600_history_returns_three_500_pages_then_100_then_empty(d3_data):
    times = d3_data.times
    cutoff = times[1599]
    for start, stop in ((1100, 1600), (600, 1100), (100, 600), (0, 100)):
        selected = request((MA20,), period="1m", end=cutoff, latest_rows=500)
        page, service, source = d3_data.run(selected, with_source=True)
        assert page.result.times == times[start:stop]
        assert page.selection.preceding_rows == min(start, 19)
        assert page.result.statistics.source_rows == stop - start + min(start, 19)
        assert source.open_calls == 1
        if start:
            assert page.source_facts.has_more
            cutoff = page.result.times[0] - timedelta(microseconds=1)
        else:
            assert not page.source_facts.has_more
            assert dict(page.result.calculations[0].fields)["value"][:19] == (None,) * 19
            cutoff = times[0] - timedelta(minutes=1)
        assert_closed(service)
    empty, service, source = d3_data.run(request((MA20,), period="1m", end=cutoff), with_source=True)
    assert empty.result is None and not source.open_calls
    assert_closed(service)


def test_daily_adjustment_basis_is_page_independent(d3_data):
    days = tuple(date.fromisoformat(day) for day in DAILY_DATES)
    latest, service, _ = d3_data.run(request((PRICE,), period="day", end=days[-1], latest_rows=11))
    assert_closed(service)
    earlier, service, _ = d3_data.run(request((PRICE,), period="day", end=days[9], latest_rows=10))
    assert_closed(service)
    assert earlier.times + latest.times == days
    assert dict(earlier.calculations[0].fields)["close"] == (5.0,) * 10
    assert dict(latest.calculations[0].fields)["close"] == (10.0,) * 11
    assert earlier.price_adjustment.basis_date == latest.price_adjustment.basis_date == days[-1]
    assert earlier.price_adjustment.basis_value == latest.price_adjustment.basis_value == 2.0


def test_macd_parameters_share_the_longest_required_history(d3_data):
    alternatives = (
        {"fast": 12, "slow": 26, "signal": 9},
        {"fast": 9, "slow": 65, "signal": 9},
        {"fast": 10, "slow": 69, "signal": 10},
    )
    calculations = tuple({"calculation_id": "macd", "parameters": params} for params in alternatives)
    selected = request(calculations, period="1m", end=d3_data.times[2049], latest_rows=500)
    page, service, source = d3_data.run(selected, with_source=True)
    assert page.result.times == d3_data.times[1550:2050]
    assert page.selection.preceding_rows > 500 and source.open_calls == 1
    assert page.result.statistics.source_rows == 500 + page.selection.preceding_rows
    for item, reference in zip(page.result.calculations, ("macd", "macd9", "macd10"), strict=True):
        expected = d3_data.references[reference][1550:2050]
        for index, field in enumerate(("dif", "dea", "hist"), 1):
            close_enough(dict(item.fields)[field], tuple(row[index] for row in expected))
    assert_closed(service)

    # The earliest available record is inside the shorter input budget for the
    # older page. The more recent page has too much earlier history to shorten.
    limited = replace(d3_data.config, max_input_rows=1600)
    short = replace(selected, end=d3_data.times[1599], calculations=(calculations[-1],))
    older, service, _ = d3_data.run(short, config=limited, with_source=True)
    assert older.selection.reached_source_origin and older.result.statistics.source_rows == 1600
    assert_closed(service)
    with pytest.raises(ResourceLimitError):
        d3_data.run(replace(selected, calculations=(calculations[-1],)), config=limited)
