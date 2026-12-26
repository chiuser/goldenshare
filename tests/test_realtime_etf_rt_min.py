from __future__ import annotations

import json
import os
import shutil
import subprocess
import time as clock
from dataclasses import replace
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from itertools import count
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from redis import Redis
from redis.exceptions import ConnectionError

from src.foundation.config import major_etf_watchlist
from src.foundation.realtime.etf_rt_min import EtfMinuteBar, EtfMinuteSourceObservation, etf_minute_end_times
from src.foundation.realtime.etf_rt_min_store import EtfMinuteAttempt, EtfMinuteStore
from src.foundation.realtime.market_clock import CN_TIMEZONE
from src.foundation.realtime.state_store import RealtimeStateStoreUnavailable


# Approved watchlist and the 2026-08-26/28 recorded session boundaries.
WATCHLIST = (
    "510300.SH", "510310.SH", "510330.SH", "159919.SZ", "510050.SH", "510500.SH", "512500.SH",
    "512100.SH", "159845.SZ", "560010.SH", "159629.SZ", "159915.SZ", "159977.SZ", "588000.SH",
)
EXPANDED_WATCHLIST = (*WATCHLIST[:5], "510180.SH", *WATCHLIST[5:], "588080.SH")
SAMPLE_DATE = date(2026, 12, 4)
_ISOLATED_REDIS_DATABASES = count(10)


def at(trade_date: date, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(trade_date, time(hour, minute), CN_TIMEZONE)


def bar(minute_end: datetime, code: str, amount: str = "0", *, freq: str = "1min") -> EtfMinuteBar:
    return EtfMinuteBar(
        minute_end.date(), code, freq, minute_end,
        Decimal("1.2345"), Decimal("1.2345"), Decimal("1.2345"), Decimal("1.2345"),
        Decimal("0"), Decimal(amount), minute_end + timedelta(seconds=3),
    )


def attempt(minute_end: datetime, attempt_id: int, rows: int = 14, **kwargs) -> EtfMinuteAttempt:
    start = minute_end + timedelta(seconds=attempt_id * 2)
    return EtfMinuteAttempt(attempt_id, start, start + timedelta(seconds=1), "response", rows, **kwargs)


def test_watchlist_uses_the_approved_order() -> None:
    assert major_etf_watchlist.load_major_etf_watchlist() == WATCHLIST
    realtime = major_etf_watchlist.load_realtime_etf_watchlist()
    assert realtime.codes_for(SAMPLE_DATE) == WATCHLIST
    assert realtime.expanded_codes == EXPANDED_WATCHLIST
    assert dict(realtime.index_groups)["上证180"] == ("510180.SH",)
    assert dict(realtime.index_groups)["科创50"] == ("588000.SH", "588080.SH")


def configure_realtime_watchlist(monkeypatch, tmp_path, *, start, rollback=None):
    original = major_etf_watchlist._REALTIME_WATCHLIST_PATH
    config = json.loads(original.read_text(encoding="utf-8"))
    config["activations"] = [{"effective_trade_date": start.isoformat(), "watchlist_version": "16"}]
    if rollback is not None:
        config["activations"].append({"effective_trade_date": rollback.isoformat(), "watchlist_version": "14"})
    path = tmp_path / "major-etf-realtime-monitor.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    monkeypatch.setattr(major_etf_watchlist, "_REALTIME_WATCHLIST_PATH", path)


def test_realtime_watchlist_resolves_trade_dates_before_during_and_after_expansion(tmp_path, monkeypatch):
    prior = SAMPLE_DATE - timedelta(days=1)
    later = SAMPLE_DATE + timedelta(days=3)
    configure_realtime_watchlist(monkeypatch, tmp_path, start=SAMPLE_DATE, rollback=later)
    realtime = major_etf_watchlist.load_realtime_etf_watchlist()
    assert realtime.codes_for(prior) == WATCHLIST
    assert realtime.codes_for(SAMPLE_DATE) == EXPANDED_WATCHLIST
    assert realtime.codes_for(later) == WATCHLIST
    assert major_etf_watchlist.load_major_etf_watchlist() == WATCHLIST
    assert major_etf_watchlist.load_major_etf_daily_watchlist() == EXPANDED_WATCHLIST


def test_realtime_watchlist_rejects_duplicate_effective_date(tmp_path, monkeypatch):
    configure_realtime_watchlist(monkeypatch, tmp_path, start=SAMPLE_DATE, rollback=SAMPLE_DATE)
    with pytest.raises(ValueError, match="严格递增"):
        major_etf_watchlist.load_realtime_etf_watchlist()


@pytest.mark.parametrize("invalid", [WATCHLIST[:-1], (*WATCHLIST[:-1], WATCHLIST[0]), (*WATCHLIST[:-1], "123456.BJ")])
def test_watchlist_rejects_bad_configuration(invalid, tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "codes.json"
    path.write_text(json.dumps(invalid))
    monkeypatch.setattr(major_etf_watchlist, "_WATCHLIST_PATH", path)
    with pytest.raises(ValueError, match="14 个不重复"):
        major_etf_watchlist.load_major_etf_watchlist()


@pytest.mark.parametrize(
    ("freq", "count", "first", "first_afternoon"),
    [
        ("1min", 241, "09:30", "13:01"),
        ("5min", 48, "09:35", "13:05"),
        ("15min", 16, "09:45", "13:15"),
        ("30min", 8, "10:00", "13:30"),
        ("60min", 4, "10:30", "14:00"),
    ],
)
def test_end_times_for_each_session(freq: str, count: int, first: str, first_afternoon: str) -> None:
    grid = etf_minute_end_times(SAMPLE_DATE, freq, is_trading_day=True)
    times = [value.strftime("%H:%M") for value in grid]
    assert len(grid) == len(set(grid)) == count
    assert times[0] == first and times[-1] == "15:00"
    assert times[times.index("11:30") + 1] == first_afternoon
    assert all(value.tzinfo == CN_TIMEZONE and value.date() == SAMPLE_DATE for value in grid)
    assert etf_minute_end_times(date(2026, 12, 6), freq, is_trading_day=False) == ()


def test_only_supported_periods_have_a_grid() -> None:
    with pytest.raises(ValueError, match="不支持的 ETF"):
        etf_minute_end_times(SAMPLE_DATE, "2min", is_trading_day=True)


def test_store_writes_only_valid_identity_and_absolute_expiry() -> None:
    client = MagicMock(spec=Redis)
    client.eval.return_value = 1
    store = EtfMinuteStore(client)
    end = at(SAMPLE_DATE, 10, 30)
    row = bar(end, WATCHLIST[0], "82176543.0123456789")
    for invalid in (
        replace(row, ts_code="520001.SH"),
        replace(row, minute_end=at(SAMPLE_DATE, 10, 29)),
        replace(row, freq="5min"),
        replace(row, amount_yuan=Decimal("-1")),
    ):
        with pytest.raises(ValueError):
            store.write_etf_minute_window(SAMPLE_DATE, "1min", end, [invalid], attempt=attempt(end, 1))
    with pytest.raises(ValueError):
        store.write_etf_minute_window(SAMPLE_DATE, "5min", at(SAMPLE_DATE, 9, 30), [], close_window=True)
    client.eval.assert_not_called()

    assert store.write_etf_minute_window(SAMPLE_DATE, "1min", end, [row], attempt=attempt(end, 1))
    _, key_count, *args = client.eval.call_args.args
    assert key_count == 16
    assert args[0] == "rt:etf:min:windows:2026-12-04:1min"
    assert args[1] == "rt:etf:min:bars:2026-12-04:1min:510300.SH"
    assert args[15] == "rt:etf:min:lease:2026-12-04:1min:10:30"
    minute, expiry, closure, supplied_attempt, bars, close, token, deadline, reason = args[16:]
    assert minute == "10:30"
    assert expiry == int(datetime(2026, 12, 6, 16, tzinfo=timezone.utc).timestamp())
    assert closure == int(datetime(2026, 12, 4, 2, 30, tzinfo=timezone.utc).timestamp())
    assert json.loads(supplied_attempt)["target_row_count"] == 1
    assert json.loads(bars)[0]["values"]["amount_yuan"] == "82176543.0123456789"
    assert json.loads(bars)[1:] == [None] * 13
    assert (close, token, deadline, reason) == (0, "", "", "")


def test_redis_errors_are_not_reported_as_missing_bars() -> None:
    client = MagicMock(spec=Redis)
    client.eval.side_effect = ConnectionError("offline")
    client.hmget.side_effect = ConnectionError("offline")
    client.pipeline.side_effect = ConnectionError("offline")
    store = EtfMinuteStore(client)
    end = at(SAMPLE_DATE, 10)
    with pytest.raises(RealtimeStateStoreUnavailable):
        store.write_etf_minute_window(SAMPLE_DATE, "1min", end, [], close_window=True)
    with pytest.raises(RealtimeStateStoreUnavailable):
        store.read_etf_minute_window(SAMPLE_DATE, "1min", end)
    with pytest.raises(RealtimeStateStoreUnavailable):
        store.read_etf_minute_series(SAMPLE_DATE, WATCHLIST[0], "1min", end, end)


@pytest.fixture
def redis_client(tmp_path: Path):
    if port := os.environ.get("GOLDENSHARE_ETF_TEST_REDIS_PORT"):
        with Redis(host="127.0.0.1", port=int(port), db=next(_ISOLATED_REDIS_DATABASES),
                   decode_responses=True, socket_timeout=1) as client:
            assert client.dbsize() == 0, "ETF 合约测试需要空的隔离 Redis 逻辑库"
            yield client
        return

    executable = shutil.which("redis-server")
    if executable is None:
        pytest.skip("需要已安装的 redis-server 运行隔离 Redis 合约验证")
    socket = tmp_path / "r.sock"
    with subprocess.Popen(
        [executable, "--port", "0", "--unixsocket", str(socket), "--dir", str(tmp_path),
         "--save", "", "--appendonly", "no"],
        stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT,
    ) as process:
        client = Redis(unix_socket_path=str(socket), decode_responses=True, socket_timeout=1)
        try:
            for _ in range(60):
                if process.poll() is not None:
                    pytest.fail(f"隔离 Redis 退出，返回码 {process.returncode}")
                try:
                    client.ping()
                    break
                except ConnectionError:
                    clock.sleep(0.05)
            else:
                pytest.fail("隔离 Redis 未就绪")
            yield client
        finally:
            client.close()
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=5)


@pytest.mark.parametrize(
    ("days_to_expansion", "expected_codes"),
    [(1, WATCHLIST), (0, EXPANDED_WATCHLIST)],
    ids=["before-expansion", "on-expansion"],
)
def test_redis_window_partial_replay_complete_and_recovery(
    redis_client, tmp_path, monkeypatch, days_to_expansion, expected_codes
) -> None:
    # Keep the window within Redis retention, but control the 14-to-16 activation independently.
    now, _ = redis_client.time()
    trade_date = datetime.fromtimestamp(now, CN_TIMEZONE).date() - timedelta(days=1)
    configure_realtime_watchlist(monkeypatch, tmp_path, start=trade_date + timedelta(days=days_to_expansion))
    end = at(trade_date, 10, 30)
    store = EtfMinuteStore(redis_client)

    empty = store.read_etf_minute_window(trade_date, "1min", end)
    assert empty.state == "not_ready" and empty.expected_codes == empty.missing_codes == expected_codes
    previous = end - timedelta(minutes=1)
    first = attempt(
        end, 1, len(expected_codes),
        observations={code: EtfMinuteSourceObservation(previous, "previous_bar") for code in expected_codes},
    )
    assert store.write_etf_minute_window(trade_date, "1min", end, [], attempt=first)
    old = store.read_etf_minute_window(trade_date, "1min", end)
    assert old.state == "not_ready" and old.missing_codes == expected_codes
    assert old.missing_details[0].last_source_minute_end == previous
    assert old.attempts[0].target_row_count == 0

    nine = [bar(end, code) for code in WATCHLIST[:9]]
    second = attempt(end, 2, len(nine))
    assert store.write_etf_minute_window(trade_date, "1min", end, nine, attempt=second)
    resumed = EtfMinuteStore(redis_client)
    partial = resumed.read_etf_minute_window(trade_date, "1min", end)
    assert partial.state == "partial"
    assert partial.missing_codes == tuple(code for code in expected_codes if code not in WATCHLIST[:9])
    assert partial.missing_details[0].source_attempt_id == 1
    assert partial.bars[0].amount_yuan == 0 and partial.bars[0].published_at == partial.attempts[1].recorded_at
    assert not resumed.write_etf_minute_window(trade_date, "1min", end, nine, attempt=second)

    rest = [bar(end, code, "123456789.01234567890123456789") for code in WATCHLIST[9:]]
    third = [bar(end, WATCHLIST[0], "1"), *rest]
    assert resumed.write_etf_minute_window(trade_date, "1min", end, third, attempt=attempt(end, 3, len(third)))
    done = resumed.read_etf_minute_window(trade_date, "1min", end)
    assert tuple(row.ts_code for row in done.bars) == WATCHLIST
    assert done.bars[0] == partial.bars[0]
    assert done.bars[-1].amount_yuan == Decimal("123456789.01234567890123456789")
    assert done.attempts[-1].conflict_codes == (WATCHLIST[0],)
    assert [item.attempt_id for item in done.attempts] == [1, 2, 3]
    if expected_codes == EXPANDED_WATCHLIST:
        assert done.state == "partial" and done.missing_codes == ("510180.SH", "588080.SH")
        extra = [bar(end, "510180.SH"), bar(end, "588080.SH")]
        assert resumed.write_etf_minute_window(trade_date, "1min", end, extra, attempt=attempt(end, 4, len(extra)))
        done = EtfMinuteStore(redis_client).read_etf_minute_window(trade_date, "1min", end)
        assert [item.attempt_id for item in done.attempts] == [1, 2, 3, 4]
    assert done.state == "complete" and not done.missing_codes
    assert tuple(row.ts_code for row in done.bars) == expected_codes


def test_redis_uses_each_windows_date_for_code_coverage_and_storage(redis_client, tmp_path, monkeypatch):
    seconds, _ = redis_client.time()
    current = datetime.fromtimestamp(seconds, CN_TIMEZONE).date() - timedelta(days=1)
    previous = current - timedelta(days=1)
    configure_realtime_watchlist(monkeypatch, tmp_path, start=current)
    store = EtfMinuteStore(redis_client)
    old_end, end = at(previous, 10, 30), at(current, 10, 30)
    old_rows = [bar(old_end, code) for code in WATCHLIST]
    assert store.write_etf_minute_window(previous, "1min", old_end, old_rows, attempt=attempt(old_end, 1))
    old_window = store.read_etf_minute_window(previous, "1min", old_end)
    assert old_window.state == "complete" and old_window.expected_codes == WATCHLIST
    assert not old_window.missing_codes
    with pytest.raises(ValueError, match="不在监控名单"):
        store.read_etf_minute_series(previous, "510180.SH", "1min", old_end, old_end)

    rows = [bar(end, code, amount=str(index)) for index, code in enumerate(EXPANDED_WATCHLIST)]
    assert store.write_etf_minute_window(current, "1min", end, rows[:-1], attempt=attempt(end, 1, 15))
    partial = store.read_etf_minute_window(current, "1min", end)
    assert partial.state == "partial" and partial.missing_codes == ("588080.SH",)
    assert store.write_etf_minute_window(current, "1min", end, rows[-1:], attempt=attempt(end, 2, 1))
    complete = EtfMinuteStore(redis_client).read_etf_minute_window(current, "1min", end)
    assert complete.state == "complete" and complete.expected_codes == EXPANDED_WATCHLIST
    assert [(row.ts_code, row.amount_yuan) for row in complete.bars] == [
        (row.ts_code, row.amount_yuan) for row in rows
    ]
    assert store.read_etf_minute_series(current, "510180.SH", "1min", end, end)[0].amount_yuan == 5
    assert store.read_etf_minute_series(current, "588080.SH", "1min", end, end)[0].amount_yuan == 15


def test_redis_three_day_retention_and_bounded_series(redis_client) -> None:
    now, _ = redis_client.time()
    today = datetime.fromtimestamp(now, CN_TIMEZONE).date()
    trade_date = today - timedelta(days=2)
    morning, afternoon = at(trade_date, 11, 30), at(trade_date, 13, 1)
    store = EtfMinuteStore(redis_client)
    code = WATCHLIST[0]
    for end in (afternoon, morning):
        assert store.write_etf_minute_window(
            trade_date, "1min", end, [bar(end, code)], attempt=attempt(end, 1), close_window=True
        )
    assert store.read_etf_minute_window(trade_date, "1min", morning).state == "gap"
    assert not store.write_etf_minute_window(
        trade_date, "1min", morning, [bar(morning, WATCHLIST[1])], attempt=attempt(morning, 2)
    )
    assert store.write_etf_minute_window(
        trade_date, "5min", morning, [bar(morning, code, "5", freq="5min")], attempt=attempt(morning, 1)
    )
    assert store.read_etf_minute_window(trade_date, "5min", morning).bars[0].amount_yuan == 5
    assert [row.minute_end for row in store.read_etf_minute_series(trade_date, code, "1min", morning, afternoon)] == [
        morning, afternoon,
    ]
    expiration = int(at(today + timedelta(days=1), 0).timestamp())
    for key in (
        f"rt:etf:min:bars:{trade_date}:1min:{code}",
        f"rt:etf:min:windows:{trade_date}:1min",
    ):
        assert redis_client.expiretime(key) == expiration
    expired_date = trade_date - timedelta(days=1)
    expired_end = at(expired_date, 11, 30)
    assert not store.write_etf_minute_window(expired_date, "1min", expired_end, [], close_window=True)
    assert store.read_etf_minute_window(expired_date, "1min", expired_end).state == "expired"
    assert not redis_client.exists(f"rt:etf:min:windows:{expired_date}:1min")


def test_redis_reclaims_expired_lease_and_preserves_unknown_attempt(redis_client) -> None:
    seconds, _ = redis_client.time()
    now = datetime.fromtimestamp(seconds, CN_TIMEZONE)
    trade_date = now.date() - timedelta(days=1)
    end = at(trade_date, 10, 30)
    deadline = now + timedelta(seconds=30)
    store = EtfMinuteStore(redis_client)
    target = (trade_date, "1min", end)
    first = EtfMinuteAttempt(1, now, None, "unknown", 0)
    assert store.start_window_attempt(
        end, "1min", token="first", slot_at=now, deadline_at=deadline, timeout=2, lease_ttl=10, attempt=first
    )
    assert not store.start_window_attempt(
        end, "1min", token="second", slot_at=now, deadline_at=deadline, timeout=2, lease_ttl=10,
        attempt=replace(first, attempt_id=2),
    )
    assert store.read_day_progress(trade_date, {"1min": (end,)})["1min", end].last_attempt_id == 1
    assert not store.write_etf_minute_window(*target, (), close_window=True, deadline_at=deadline)

    # Simulate lease expiry using Redis itself; the persisted unknown attempt remains.
    assert redis_client.expireat(f"rt:etf:min:lease:{trade_date}:1min:10:30", seconds)
    resumed = EtfMinuteStore(redis_client)
    assert resumed.start_window_attempt(
        end, "1min", token="second", slot_at=now, deadline_at=deadline, timeout=2, lease_ttl=10,
        attempt=replace(first, attempt_id=2),
    )
    result = replace(first, returned_at=now, outcome="response", source_row_count=1)
    assert not store.write_etf_minute_window(
        *target, [bar(end, WATCHLIST[0], "9")], attempt=result, lease_token="first", deadline_at=deadline
    )
    assert resumed.write_etf_minute_window(
        *target, [bar(end, WATCHLIST[0], "3.0001")], attempt=replace(result, attempt_id=2),
        lease_token="second", deadline_at=deadline,
    )
    window = resumed.read_etf_minute_window(*target)
    assert window.bars[0].amount_yuan == Decimal("3.0001")
    assert [item.outcome for item in window.attempts] == ["unknown", "response"]
    assert not redis_client.exists(f"rt:etf:min:lease:{trade_date}:1min:10:30")
