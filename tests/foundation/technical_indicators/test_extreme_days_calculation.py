"""Within-page highs and lows, including ties and the left boundary."""

from dataclasses import replace

import pytest

from test_cci_calculation import write_hlcv
from test_nine_turn_calculation import _config, _request, _service
from test_registry_dependencies import instance
from test_streak_calculation import assert_cancel_retries, assert_stock_daily_scope


@pytest.mark.parametrize("batch_rows", [1, 2, 5])
def test_extreme_days_includes_current_and_stops_at_a_tie(tmp_path, batch_rows):
    days = write_hlcv(tmp_path, ((12, 5, 9, 10), (9, 8, 9, 10), (10, 7, 9, 10), (11, 6, 9, 10), (11, 6, 9, 10)))
    service = _service(_config(tmp_path, batch_rows=batch_rows))
    result = service.calculate(_request(days[-1], count=5, calculations=(instance("extreme_days"),)))
    assert result.times == days and result.statistics.source_rows == 5
    assert dict(result.calculations[0].fields) == {
        "topdays": (1, 1, 2, 3, 1), "lowdays": (1, 1, 2, 3, 1),
        "topdays_exact": (0, 1, 1, 1, 1), "lowdays_exact": (0, 1, 1, 1, 1),
    }


def test_extreme_days_finds_each_stop_separately_and_ignores_shared_prehistory(tmp_path):
    days = write_hlcv(tmp_path, ((30, 2, 10, 10), (14, 9, 11, 10), (12, 4, 10, 10),
                                 (13, 5, 11, 10), (14, 3, 12, 10)))
    service = _service(_config(tmp_path, batch_rows=2))
    request = _request(days[-1], count=3, calculations=(instance("streak"), instance("extreme_days")))
    alone = service.calculate(replace(request, calculations=(instance("extreme_days"),)))
    both = service.calculate(request)
    combined = service.calculate(replace(request, calculations=(*request.calculations, instance("ma", period=3))))
    assert alone.times == both.times == combined.times == days[-3:]
    assert alone.statistics.source_rows == both.statistics.source_rows == 3
    assert combined.statistics.source_rows == 5
    assert alone.calculations[0] == both.calculations[1] == combined.calculations[1]
    assert both.calculations[0] == combined.calculations[0]
    assert dict(alone.calculations[0].fields) == {
        "topdays": (1, 2, 3), "lowdays": (1, 1, 3), "topdays_exact": (0, 0, 0), "lowdays_exact": (0, 1, 0),
    }


def test_extreme_days_widest_page_keeps_the_full_bounds(tmp_path):
    days = write_hlcv(tmp_path, [(1_001+i, 500-i, 800, 10) for i in range(500)])
    result = _service(_config(tmp_path, batch_rows=500)).calculate(
        _request(days[-1], count=500, calculations=(instance("extreme_days"),)),
    )
    assert result.times == days and result.statistics.source_rows == 500
    bounds = tuple(range(1, 501))
    assert dict(result.calculations[0].fields) == {
        "topdays": bounds, "lowdays": bounds, "topdays_exact": (0,)*500, "lowdays_exact": (0,)*500,
    }


def test_extreme_days_discovery_and_rejection_before_reading(tmp_path, monkeypatch):
    assert_stock_daily_scope(tmp_path, monkeypatch, "extreme_days", tuple(
        (name, False) for name in ("topdays", "lowdays", "topdays_exact", "lowdays_exact")
    ))


def test_cancelled_extreme_days_releases_page_history_and_retries(tmp_path, monkeypatch):
    days = write_hlcv(tmp_path, ((12, 5, 9, 10), (9, 8, 9, 10), (10, 7, 9, 10)))
    request = _request(days[-1], count=3, calculations=(instance("streak"), instance("extreme_days")))
    assert_cancel_retries(_config(tmp_path, batch_rows=2), request, monkeypatch, "extreme_days",
                          cancelled_rows=2, retried_rows=3)
