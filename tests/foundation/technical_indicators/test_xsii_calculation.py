"""XSII start, variable-weight recurrence, dependency reuse and page budget."""

from dataclasses import replace

import pytest

from goldenshare_technical_indicators.errors import ResourceLimitError
from goldenshare_technical_indicators.executor import DuckDBExecutor
from test_cci_calculation import write_hlcv
from test_nine_turn_calculation import _config, _request, _service, _write_daily_lake
from test_registry_dependencies import instance
from test_streak_calculation import assert_cancel_retries, assert_stock_daily_scope


@pytest.mark.parametrize("batch_rows", [1, 3, 20])
def test_xsii_first_short_and_adaptive_results_match_the_independent_formulas(tmp_path, batch_rows):
    days = _write_daily_lake(tmp_path, (100,)*19 + (120,))
    result = _service(_config(tmp_path, batch_rows=batch_rows)).calculate(_request(
        days[-1], count=20, calculations=(instance("xsii"),),
    ))
    assert result.times == days and result.statistics.source_rows == 20
    middle = 100 + 380 / 101
    assert dict(result.calculations[0].fields) == {
        "td1": (None,)*4 + (102,)*15 + (pytest.approx(106.08),),
        "td2": (None,)*4 + (98,)*15 + (pytest.approx(101.92),),
        "td3": (107,)*19 + (pytest.approx(middle * 1.07),),
        "td4": (93,)*19 + (pytest.approx(middle * 0.93),),
    }


def test_xsii_zero_weight_preserves_the_previous_center(tmp_path):
    days = write_hlcv(tmp_path, ((100, 100, 100, 10),)*19 + ((120, 44, 120, 10),))
    result = _service(_config(tmp_path, batch_rows=2)).calculate(_request(
        days[-1], calculations=(instance("xsii"),),
    ))
    # At the last bar, both the weighted price and the 20-close mean are 101.
    assert dict(result.calculations[0].fields) == {
        "td1": (pytest.approx(102.204),), "td2": (pytest.approx(98.196),), "td3": (107,), "td4": (93,),
    }


def test_xsii_undefined_weight_preserves_state_and_output_alignment(tmp_path):
    days = _write_daily_lake(tmp_path, (100,) + (0,)*20 + (20,))
    result = _service(_config(tmp_path, batch_rows=1)).calculate(_request(
        days[-1], count=3, calculations=(instance("xsii"),),
    ))
    # On the middle row the 20-day close mean is zero. On the final row
    # it is 1, so the formula applies weight 19 to 20 and carries the old zero.
    values = dict(result.calculations[0].fields)
    assert result.times == days[-3:]
    assert values["td3"] == (0, None, pytest.approx(380 * 1.07))
    assert values["td4"] == (0, None, pytest.approx(380 * 0.93))
    assert values["td1"] == (0, 0, pytest.approx(4.08))
    assert values["td2"] == (0, 0, pytest.approx(3.92))


def test_xsii_honors_its_start_when_other_indicators_need_more_history(tmp_path):
    days = _write_daily_lake(tmp_path, (2000, 1800, 1600) + (100,)*17 + (110, 100) + (100,)*733)
    config = _config(tmp_path, batch_rows=127)
    service = _service(config)
    base = _request(days[-1], count=3, calculations=(instance("xsii"),))
    alone = service.calculate(base)
    counters = (instance("streak"), instance("extreme_days"))
    merged = service.calculate(replace(base, calculations=(*base.calculations, *counters)))
    extended = service.calculate(replace(base, calculations=(*base.calculations, *counters, instance("ma", period=752))))
    assert alone.times == merged.times == extended.times == days[-3:]
    assert alone.statistics.source_rows == merged.statistics.source_rows == 753
    assert extended.statistics.source_rows == 754
    assert alone.source.read_start == days[-753] and extended.source.read_start == days[-754]
    assert alone.calculations == merged.calculations[:1] == extended.calculations[:1]
    assert merged.calculations[1:] == extended.calculations[1:3]
    counter_only = service.calculate(replace(base, calculations=counters))
    assert counter_only.calculations == merged.calculations[1:]
    with pytest.raises(ResourceLimitError):
        _service(replace(config, max_input_rows=752)).calculate(base)


def test_xsii_shares_existing_close_mean_with_ma_and_weighted_price_between_tracks(tmp_path, monkeypatch):
    days = _write_daily_lake(tmp_path, (100,) * 24)
    execute = DuckDBExecutor.execute
    steps = []

    def record(executor, step):
        steps.append(step.name)
        return execute(executor, step)

    monkeypatch.setattr(DuckDBExecutor, "execute", record)
    result = _service(_config(tmp_path, batch_rows=8)).calculate(_request(
        days[-1], count=3, calculations=(instance("xsii"), instance("ma", period=20)),
    ))
    assert result.statistics.source_rows == 24
    assert steps.count("rolling_mean") == steps.count("xsii_weighted_price") == steps.count("xsii_dma") == 3
    assert dict(result.calculations[1].fields) == {"value": (100,)*3}


def test_xsii_discovery_and_rejection_before_reading(tmp_path, monkeypatch):
    assert_stock_daily_scope(tmp_path, monkeypatch, "xsii", tuple((name, True) for name in ("td1", "td2", "td3", "td4")),
                             ("xsii_weighted_price", "xsii_dma"))


def test_cancelled_xsii_and_counts_retry_with_fresh_state(tmp_path, monkeypatch):
    days = _write_daily_lake(tmp_path, tuple(range(10, 36)))
    request = _request(days[-1], count=3,
                       calculations=(instance("streak"), instance("extreme_days"), instance("xsii")))
    assert_cancel_retries(_config(tmp_path, batch_rows=2), request, monkeypatch, "update_xsii_state",
                          cancelled_rows=24, retried_rows=26, stop_seq=24)
