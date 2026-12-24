from __future__ import annotations

import os
import shlex
import subprocess
import sys
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from src.cli_parts.realtime_handlers import run_realtime_collector_serve
from src.foundation.models.meta.realtime_runtime_config import RealtimeRuntimeConfigRecord
from src.foundation.realtime import InMemoryRealtimeStateStore
from src.foundation.realtime.collector_service import RealtimeCollectorCycleResult, RealtimeCollectorFeedRun
from src.foundation.realtime.config_catalog import ETF_RT_DAILY_FEED_KEY
from tests.realtime_runtime_config_helpers import make_realtime_runtime_config, seed_realtime_runtime_config


def test_realtime_collector_cli_uses_generic_command_only() -> None:
    cli_text = Path("src/cli.py").read_text(encoding="utf-8")
    handler_text = Path("src/cli_parts/realtime_handlers.py").read_text(encoding="utf-8")

    assert '@app.command("realtime-collector-serve")' in cli_text
    assert "run_realtime_collector_serve" in handler_text
    assert "realtime-stock-rt-daily-serve" not in cli_text
    assert "realtime-stock-rt-daily-serve" not in handler_text


def _collector_command() -> list[str]:
    unit_text = Path("scripts/goldenshare-realtime-collector.service").read_text(encoding="utf-8")
    (command,) = [line.removeprefix("ExecStart=") for line in unit_text.splitlines() if line.startswith("ExecStart=")]
    return shlex.split(command)


def test_realtime_collector_systemd_unit_uses_generic_command() -> None:
    executable, *args = _collector_command()
    assert executable == "/opt/goldenshare/goldenshare/.venv/bin/python"
    assert args == ["-m", "src.cli_parts.realtime_entry", "realtime-collector-serve"]
    result = subprocess.run(
        [sys.executable, *args, "--help"], capture_output=True, text=True, check=True,
        env={**os.environ, "NO_COLOR": "1"},
    )
    assert "realtime-collector-serve" in result.stdout
    assert "--max-cycles" in result.stdout


def test_collector_child_bootstrap_does_not_import_cli() -> None:
    # Python spawn re-executes the parent's entry module as __mp_main__.
    # Use a fresh interpreter: the test process already imported CLI handlers.
    _, _, module, _ = _collector_command()
    probe = (
        "import runpy, sys\n"
        "runpy.run_module(sys.argv[1], run_name='__mp_main__')\n"
        "assert 'src.cli' not in sys.modules\n"
        "assert 'src.cli_parts.ops_handlers' not in sys.modules"
    )
    subprocess.run([sys.executable, "-c", probe, module], check=True)


def test_realtime_collector_cli_loads_runtime_config_from_database(mocker) -> None:
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    with engine.begin() as connection:
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS foundation")
        RealtimeRuntimeConfigRecord.__table__.create(connection)
    testing_session_local = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    with testing_session_local() as session:
        seed_realtime_runtime_config(session, daily={"lease_ttl_seconds": 55})

    collector = mocker.Mock()
    collector.run_due_cycle.return_value = SimpleNamespace(feed_runs=(), next_sleep_seconds=0.1)
    collector_cls = mocker.patch("src.cli_parts.realtime_handlers.RealtimeCollectorService", return_value=collector)
    store = InMemoryRealtimeStateStore()
    mocker.patch("src.cli_parts.realtime_handlers.build_realtime_state_store", return_value=store)

    run_realtime_collector_serve(
        session_local=testing_session_local,
        max_cycles=1,
        echo_fn=lambda _message: None,
    )

    passed_config = collector_cls.call_args.kwargs["config"]
    assert passed_config.stock_rt_daily.lease_ttl_seconds == 55
    assert store.index_minute_store().active()["enabled"] is False
    collector.run_due_cycle.assert_called_once()


def test_realtime_collector_cli_finishes_successful_etf_batch_without_alert_session(mocker) -> None:
    config_session = mocker.Mock()
    cycle_session = mocker.Mock()
    session_local = mocker.Mock(side_effect=[nullcontext(config_session), nullcontext(cycle_session)])
    config = make_realtime_runtime_config(etf={"enabled": True})
    mocker.patch("src.cli_parts.realtime_handlers.get_realtime_runtime_config", return_value=config)
    mocker.patch("src.cli_parts.realtime_handlers.build_realtime_state_store", return_value=InMemoryRealtimeStateStore())

    collector = mocker.Mock()
    collector.run_due_cycle.return_value = RealtimeCollectorCycleResult(
        feed_runs=(
            RealtimeCollectorFeedRun(
                feed_key=ETF_RT_DAILY_FEED_KEY,
                status="ok",
                collection_status="open",
                batch_id="etf-batch",
                fetched_rows=1,
                snapshot_count=1,
                delta_count=1,
                invalid_count=0,
            ),
        ),
        next_sleep_seconds=0.1,
    )
    mocker.patch("src.cli_parts.realtime_handlers.RealtimeCollectorService", return_value=collector)
    messages: list[str] = []

    run_realtime_collector_serve(session_local=session_local, max_cycles=1, echo_fn=messages.append)

    collector.run_due_cycle.assert_called_once_with(cycle_session)
    assert session_local.call_count == 2
    assert messages == [
        f"realtime-collector-serve: cycle=1 feed_key={ETF_RT_DAILY_FEED_KEY} status=ok "
        "collection_status=open batch_id=etf-batch fetched=1 snapshots=1 deltas=1 invalid=0"
    ]
