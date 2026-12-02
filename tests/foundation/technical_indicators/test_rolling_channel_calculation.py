"""Donchian and Williams outputs from the shared rolling extrema."""

from time import monotonic

import pytest

from goldenshare_technical_indicators.errors import CalculationCancelledError, CalculationUnsupportedError
from goldenshare_technical_indicators.execution_control import ExecutionControl
from goldenshare_technical_indicators.executor import DuckDBExecutor
from test_nine_turn_calculation import _config, _request, _service, _write_daily_lake
from test_registry_dependencies import instance


@pytest.mark.parametrize("batch_rows", [1, 3, 8])
def test_channel_and_williams_hand_values_and_flat_window(tmp_path, batch_rows):
    dates = _write_daily_lake(tmp_path, (8, 8, 8, 2, 4, 5, 7))
    service = _service(_config(tmp_path, batch_rows=batch_rows))
    result = service.calculate(_request(dates[-1], count=7,
        calculations=(instance("taq", period=3), instance("wr", period=3))))
    assert result.times == dates
    assert dict(result.calculations[0].fields) == {
        "middle": (None, None, 8, 5, 5, 3.5, 5.5),
        "upper": (None, None, 8, 8, 8, 5, 7),
        "lower": (None, None, 8, 2, 2, 2, 4),
    }
    value = dict(result.calculations[1].fields)["value"]
    assert value[:3] == (None, None, None)
    assert value[3:] == pytest.approx((-100, -400/6, 0, 0))
    single = service.calculate(_request(dates[-1], calculations=(instance("taq", period=1), instance("wr", period=1))))
    assert dict(single.calculations[0].fields) == dict.fromkeys(("middle", "upper", "lower"), (7.0,))
    assert dict(single.calculations[1].fields) == {"value": (None,)}


def test_rolling_channel_defaults_share_only_matching_windows(tmp_path, monkeypatch):
    dates = _write_daily_lake(tmp_path, tuple(range(500, 526)))
    service = _service(_config(tmp_path))
    execute = DuckDBExecutor.execute
    windows = []

    def record(executor, step):
        if step.name == "rolling_extrema":
            windows.append(step.output_tables[0])
        return execute(executor, step)

    monkeypatch.setattr(DuckDBExecutor, "execute", record)
    result = service.calculate(_request(dates[-1], calculations=(instance("taq"), instance("wr"))))
    assert result.statistics.source_rows == 20
    assert len(set(windows)) == len(windows) == 2
    assert tuple(dict(x.parameters)["period"] for x in result.calculations) == (20, 14)
    windows.clear()
    result = service.calculate(_request(dates[-1], calculations=(
        instance("taq", period=14), instance("wr"), instance("kdj", window=14))))
    assert len(windows) == 1 and result.statistics.source_rows == len(dates)
    for kind, period, adjustment in (("index", "day", "none"), ("stock", "week", "qfq")):
        for indicator in ("taq", "wr"):
            with pytest.raises(CalculationUnsupportedError):
                service.calculate(_request(dates[-1], kind=kind, period=period, adjustment=adjustment,
                    calculations=(instance(indicator),)))


def test_cancel_while_composing_channel_then_retry(tmp_path, monkeypatch):
    dates = _write_daily_lake(tmp_path, (8, 9, 6, 7, 9, 10))
    config = _config(tmp_path, batch_rows=2)
    request = _request(dates[-1], count=6, calculations=(instance("taq", period=2), instance("wr", period=2)))
    expected = _service(config).calculate(request)
    control = ExecutionControl(arrived_at=monotonic(), config=config)
    execute = DuckDBExecutor.execute

    def cancel_after_taq(executor, step):
        result = execute(executor, step)
        if step.name == "taq":
            control.request_stop("cancel")
        return result

    with monkeypatch.context() as patch:
        patch.setattr(DuckDBExecutor, "execute", cancel_after_taq)
        with pytest.raises(CalculationCancelledError):
            _service(config, control=control).calculate(request)
    actual = _service(config).calculate(request)
    assert control.resources_released_at is not None
    assert (actual.times, actual.calculations) == (expected.times, expected.calculations)
