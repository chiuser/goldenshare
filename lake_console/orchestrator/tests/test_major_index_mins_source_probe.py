import pytest

from orchestrator.defs.asset_guards.major_index_mins_source_probe import (
    probe_major_index_mins_source,
)
from orchestrator.defs.resources import TushareResult
from orchestrator.defs.run_contracts.major_index_mins import (
    MAJOR_INDEX_MINS_DAILY_CODES,
    MAJOR_INDEX_MINS_SOURCE_COLUMNS,
)
from orchestrator.defs.tushare_request_policy import TushareRequestPolicy


class _FakeTushare:
    def __init__(self, *, missing_code: str | None = None) -> None:
        self.missing_code = missing_code
        self.calls: list[tuple[str, dict[str, object], tuple[str, ...]]] = []

    def call(self, api_name, params, fields):
        self.calls.append((api_name, dict(params), tuple(fields)))
        code = str(params["ts_code"])
        if code == self.missing_code or params["offset"]:
            return TushareResult(rows=[], columns=tuple(fields), metadata={})
        exchange = "XSHG" if code.endswith(".SH") else "XSHE"
        row = {
            "ts_code": code,
            "freq": str(params["freq"]),
            "trade_time": "2026-08-04 15:00:00",
            "open": 1.0,
            "close": 1.1,
            "high": 1.2,
            "low": 0.9,
            "vol": 10.0,
            "amount": 11.0,
            "exchange": exchange,
            "vwap": 1.05,
        }
        return TushareResult(rows=[row], columns=tuple(fields), metadata={})


def _policy() -> TushareRequestPolicy:
    return TushareRequestPolicy(
        minimum_interval_seconds=0,
        max_retries=0,
        max_requests=20,
        max_elapsed_seconds=30,
    )


def test_probe_requests_only_ten_online_codes_once() -> None:
    tushare = _FakeTushare()
    result = probe_major_index_mins_source(
        tushare=tushare,
        trade_date="2026-08-04",
        request_policy=_policy(),
    )
    assert result.ready is True
    assert result.source_freq == "1min"
    assert result.returned_code_count == 10
    assert result.request_count == 10
    assert len(tushare.calls) == 10
    assert "899050.BJ" not in {call[1]["ts_code"] for call in tushare.calls}
    assert all(call[0] == "idx_mins" for call in tushare.calls)
    assert all(p["start_date"] == p["end_date"] == "2026-08-04 15:00:00"
               for _, p, _ in tushare.calls)
    assert all(call[2] == MAJOR_INDEX_MINS_SOURCE_COLUMNS for call in tushare.calls)
    assert tuple(call[1]["ts_code"] for call in tushare.calls) == (
        MAJOR_INDEX_MINS_DAILY_CODES
    )


def test_probe_fails_closed_when_one_online_code_is_empty() -> None:
    result = probe_major_index_mins_source(
        tushare=_FakeTushare(missing_code=MAJOR_INDEX_MINS_DAILY_CODES[-1]),
        trade_date="2026-08-04",
        request_policy=_policy(),
    )
    assert result.ready is False
    assert result.reason_code == "source_probe_incomplete"
    assert result.returned_code_count == 9


def test_probe_accepts_one_explicit_missing_source_frequency() -> None:
    tushare = _FakeTushare()
    result = probe_major_index_mins_source(
        tushare=tushare,
        trade_date="2026-08-04",
        source_freq="5min",
        request_policy=_policy(),
    )
    assert result.ready is True
    assert result.source_freq == "5min"
    assert result.request_count == 10
    assert {call[1]["freq"] for call in tushare.calls} == {"5min"}


def test_probe_rejects_unknown_source_frequency_before_request() -> None:
    tushare = _FakeTushare()
    with pytest.raises(ValueError, match="source frequency must be one of"):
        probe_major_index_mins_source(
            tushare=tushare,
            trade_date="2026-08-04",
            source_freq="90min",
            request_policy=_policy(),
        )
    assert tushare.calls == []


class _SessionSource(_FakeTushare):
    """Independent CN session clock. See LLD §§21.1, 34 and 35 for real time grids."""

    def __init__(self, fault=None):
        super().__init__()
        self.fault = fault

    def call(self, api_name, params, fields):
        result = super().call(api_name, params, fields)
        day = params["start_date"][:10]
        step = int(params["freq"][:-3])
        minutes = [570, *range(570 + step, 691, step), *range(780 + step, 901, step)]
        rows = [
            dict(result.rows[0], trade_time=f"{day} {m // 60:02}:{m % 60:02}:00")
            for m in reversed(minutes)
        ]
        if params["ts_code"] == "399001.SZ":
            if self.fault == "empty":
                rows.clear()
            elif self.fault == "missing":
                rows.pop(1)  # Keeps the 15:00 close.
            elif self.fault == "extra":
                rows.append(dict(rows[0], trade_time=f"{day} 12:00:00"))
            elif self.fault == "duplicate":
                rows.append(rows[0])
            elif self.fault == "shifted":
                rows[1]["trade_time"] = f"{day} 12:00:00"
            elif self.fault == "date":
                rows[0]["trade_time"] = "2026-08-11 15:00:00"
            elif self.fault == "code":
                rows[0]["ts_code"] = "399006.SZ"
            elif self.fault == "frequency":
                rows[0]["freq"] = "30min"
        if params["start_date"] == params["end_date"]:
            rows = [row for row in rows if row["trade_time"] == params["start_date"]]
        return TushareResult(rows=rows, columns=result.columns, metadata={})


@pytest.mark.parametrize("freq", ["1min", "5min", "15min", "30min", "60min"])
def test_full_session_accepts_reverse_order_and_checks_one_day_only(freq):
    source = _SessionSource()
    result = probe_major_index_mins_source(
        tushare=source, trade_date="2026-08-12", source_freq=freq,
        full_session=True, request_policy=_policy(),
    )
    assert result.ready and result.returned_code_count == result.request_count == 10
    assert len(source.calls) == 10
    for api, params, fields in source.calls:
        assert api == "idx_mins"
        assert params["freq"] == freq
        assert params["start_date"] == "2026-08-12 00:00:00"
        assert params["end_date"] == "2026-08-12 23:59:59"
        assert (params["limit"], params["offset"]) == (8000, 0)
        assert fields == MAJOR_INDEX_MINS_SOURCE_COLUMNS


@pytest.mark.parametrize(
    "fault", ["empty", "missing", "extra", "duplicate", "shifted", "date", "code", "frequency"],
)
def test_retry_refuses_partial_or_wrong_session_even_with_close(fault):
    result = probe_major_index_mins_source(
        tushare=_SessionSource(fault), trade_date="2026-08-12", source_freq="5min",
        full_session=True, request_policy=_policy(),
    )
    assert not result.ready
    assert result.request_count == 10
    assert result.returned_code_count == 9


def test_retry_stops_at_existing_request_budget(monkeypatch):
    # 60min has five rows per code. Two rows per page forces a third page.
    monkeypatch.setattr(
        "orchestrator.defs.asset_guards.major_index_mins_source_probe.MAJOR_INDEX_MINS_PAGE_LIMIT", 2,
    )
    source = _SessionSource()
    calls = []

    class Paged:
        def call(self, api_name, params, fields):
            calls.append((params["ts_code"], params["offset"]))
            batch = source.call(api_name, {**params, "offset": 0}, fields)
            start = params["offset"]
            return TushareResult(rows=batch.rows[start:start + 2], columns=batch.columns, metadata={})

    result = probe_major_index_mins_source(
        tushare=Paged(), trade_date="2026-12-18", source_freq="60min",
        full_session=True, request_policy=_policy(),
    )
    assert not result.ready and result.reason_code == "source_probe_request_failed"
    assert len(calls) == result.request_count == 20
    assert calls[:3] == [("000001.SH", 0), ("000001.SH", 2), ("000001.SH", 4)]
