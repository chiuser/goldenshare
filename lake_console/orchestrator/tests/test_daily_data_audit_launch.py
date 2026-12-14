"""§15.4 local scheduling and audit activity, with no live services or webhook."""

import fcntl
import json
from contextlib import closing
from datetime import datetime
from pathlib import Path

import pytest

from orchestrator.maintenance import audit_notification_launch as launch
from tests import test_daily_data_audit_notifications as n
from tests import test_daily_data_audit_plan_recovery as p

CONFIG = {
    launch.START: "2026-12-14",
    launch.WEBHOOK: "https://open.feishu.cn/open-apis/bot/v2/hook/fixture",
    launch.SECRET: "isolated-secret",
}


def _private(directory, config):
    path = directory / "settings.json"
    path.write_text(json.dumps(config))
    path.chmod(0o600)
    return path


def test_approved_wall_clock_slots_and_private_handoff(tmp_path, monkeypatch):
    project = tmp_path / "project"
    directory = tmp_path / "private"
    directory.mkdir(mode=0o700)
    job = launch.launch_agent(project, directory)
    assert job["StartCalendarInterval"] == [{"Minute": m} for m in (0, 10, 20, 30, 40, 50)]
    assert job["WorkingDirectory"] == str(project)
    assert job["ProgramArguments"] == [
        str(project / ".venv/bin/python"), "-I", "-B", str(directory / "run.py"), "--once",
    ]
    assert not {"KeepAlive", "RunAtLoad", "StartInterval", "EnvironmentVariables"} & job.keys()
    assert all(Path(job[key]).parent == directory for key in ("StandardOutPath", "StandardErrorPath"))
    assert not any(v in str(job) for v in CONFIG.values())

    monkeypatch.setattr(launch, "__file__", str(directory / "run.py"))
    monkeypatch.setattr("sys.argv", ["run.py", "--once"])
    monkeypatch.setenv("GOLDENSHARE_FEISHU_WEBHOOK_URL", "old-unrelated")
    monkeypatch.setenv(launch.SECRET, "inherited")
    monkeypatch.setattr(launch.os, "umask", lambda _: None)
    handoffs = []
    monkeypatch.setattr(launch.os, "execve", lambda exe, args, env: handoffs.append((args, env)))
    for secret in ("first", "second"):
        _private(directory, {**CONFIG, launch.SECRET: secret})
        launch.main()
        args, env = handoffs[-1]
        assert args[-3:] == ["-m", "orchestrator.maintenance.daily_data_audit_notifications", "--once"]
        assert "GOLDENSHARE_FEISHU_WEBHOOK_URL" not in env
        assert env[launch.SECRET] == secret and env[launch.START] == "2026-12-14"
        assert secret not in args and CONFIG[launch.WEBHOOK] not in args
    _private(directory, {launch.START: "2026-12-14"})
    monkeypatch.setattr("sys.argv", ["run.py", "--reconcile-revision", "2026-12-15"])
    launch.main()
    assert handoffs[-1][0][-2:] == ["--reconcile-revision", "2026-12-15"]
    assert not {launch.SECRET, launch.WEBHOOK} & handoffs[-1][1].keys()


@pytest.mark.parametrize("defect", ["missing", "generic", "empty", "bad_date", "public", "directory", "malformed"])
def test_launcher_stops_without_showing_settings(tmp_path, monkeypatch, capsys, defect):
    tmp_path.chmod(0o700)
    monkeypatch.setattr(launch, "__file__", str(tmp_path / "run.py"))
    monkeypatch.setattr("sys.argv", ["run.py", "--once"])
    monkeypatch.setattr(launch.os, "umask", lambda _: None)
    monkeypatch.setattr(launch.os, "execve", lambda *_: pytest.fail("Must not use inherited credentials"))
    for key, value in CONFIG.items():
        monkeypatch.setenv(key, value)
    data = CONFIG.copy()
    if defect == "generic":
        data["GOLDENSHARE_FEISHU_WEBHOOK_SECRET"] = data.pop(launch.SECRET)
    elif defect == "empty":
        data[launch.SECRET] = "   "
    elif defect == "bad_date":
        data[launch.START] = "2026-13-14"
    if defect != "missing":
        path = _private(tmp_path, data)
        if defect == "public":
            path.chmod(0o644)
        elif defect == "directory":
            tmp_path.chmod(0o755)
        elif defect == "malformed":
            path.write_text(CONFIG[launch.SECRET])
    assert launch.main() == 1
    out = capsys.readouterr()
    event = json.loads(out.err)
    assert not out.out and set(event) == {"at", "stage", "status", "error"}
    assert event["status"] == "failed" and event["stage"] == "launch"
    assert not any(CONFIG[key] in out.err for key in (launch.WEBHOOK, launch.SECRET))


@pytest.fixture
def once(tmp_path, monkeypatch, capsys):
    class Clock(datetime):
        at = datetime(2026, 12, 14, 17, 0, tzinfo=n.registry.SHANGHAI)

        @classmethod
        def now(cls, tz=None):
            return cls.at.astimezone(tz)

    monkeypatch.setattr(n.notifications, "STATE_DIR", tmp_path)
    monkeypatch.setattr(n.notifications, "datetime", Clock)
    monkeypatch.setattr(n.notifications, "read_calendar", lambda *_args, **_kw: p.CALENDAR)
    monkeypatch.setattr(n.source, "_query", lambda *_: pytest.fail("No live DG"))
    monkeypatch.setattr(n.feishu.request, "build_opener", lambda *_: pytest.fail("No live Feishu"))
    monkeypatch.setattr("sys.argv", ["audit-notifications", "--once"])
    for key, value in CONFIG.items():
        monkeypatch.setenv(key, value)

    def check(at=None, exit_code=0):
        if at:
            Clock.at = datetime.fromisoformat(at + "+08:00")
        assert n.notifications.main() == exit_code
        output = capsys.readouterr()
        assert not any(v in str(output) for v in (CONFIG[launch.SECRET], CONFIG[launch.WEBHOOK], "private-message"))
        start, end = [json.loads(line) for line in output.err.splitlines()]
        assert start["status"] == "started"
        assert start["started_at"] == end["started_at"] <= end["finished_at"]
        return end

    return check


def test_activity_before_start_lock_calendar_and_configuration(once, tmp_path, monkeypatch):
    assert once()["status"] == "before_start"
    with (tmp_path / "poll.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert once()["status"] == "locked"
    monkeypatch.setattr(n.notifications, "read_calendar", lambda *_args, **_kw: {})
    assert once()["status"] == "calendar_unknown"
    monkeypatch.setenv(launch.WEBHOOK, "private-message")
    assert once(exit_code=1)["status"] == "failed"
    with closing(n.open_ledger(tmp_path / "delivery.sqlite3", read_only=True)) as db:
        assert not db.execute("SELECT 1 FROM review").fetchall()


def test_latest_report_and_unchanged_version_are_distinct(once, monkeypatch):
    ready = n._snapshot(n.MONDAY, 1)

    def respond(doc, variables, _deadline):
        if doc == n.source._RUNS:
            return {"runsOrError": {"__typename": "Runs", "results": [{"runId": ready.run_id}]}}
        return {"logsForRun": {"events": [{
            "stepKey": "generate_data_audit_summary",
            "metadataEntries": [{"label": "data_audit_summary", "jsonString": json.dumps(ready.report)}],
        }]}}

    monkeypatch.setattr(n.source, "_query", respond)
    for minute, state in [("01", "no_new_notices"), ("10", "unchanged")]:
        summary = once("2026-12-15T00:" + minute + ":00")
        review, = summary["reviews"]
        assert review["state"] == state and review["day"] == "2026-12-14"
        assert review["run_id"] == ready.run_id and review["generated_at"] == ready.report["generated_at"]
        assert not summary["planned"] and not summary["deliveries"]


def test_missing_deadline_and_failed_delivery_diagnostics(once, monkeypatch):
    def missing(doc, variables, deadline):
        assert doc == n.source._RUNS
        return {"runsOrError": {"__typename": "Runs", "results": []}}

    class Sender:
        def open(self, request, *, timeout):
            raise TimeoutError("private-message")

    monkeypatch.setattr(n.source, "_query", missing)
    monkeypatch.setattr(n.feishu.request, "build_opener", lambda *_: Sender())
    early = once("2026-12-15T00:09:59")
    assert not early["reviews"][0]["report_alert"] and not early["deliveries"]
    due = once("2026-12-15T00:10:00")
    review, = due["reviews"]
    assert review["report_alert"] and review["candidates"] == 1 and review["reserved"] == due["planned"]
    sent, = due["deliveries"]
    assert sent["status"] == "indeterminate" and sent["batch"] == due["planned"][0]
    assert due["status"] == "delivery_failed"
    assert not once("2026-12-15T00:20:00")["deliveries"]


def test_reservation_and_actual_final_status_after_second_rate_limit(tmp_path):
    with closing(n.open_ledger(tmp_path / "ledger.sqlite3")) as db:
        book = n.DeliveryLedger(db)
        snapshot = p.snapshot(p.TUESDAY, 1, missed=True)
        for expected in ("retryable", "rejected"):
            activity = {}
            selected = n.notifications.prepare_round(
                book, datetime(2026, 12, 16, 0, 10, tzinfo=n.registry.SHANGHAI), p.TUESDAY, lambda _: p.CALENDAR,
                lambda *_: snapshot, verify_overdue=n._no_publications, activity=activity,
            )
            n.notifications.deliver_round(book, selected, "unused", "fixture",
                                          send=lambda *_: n.CardReceipt("retryable", 11232), activity=activity)
            sent, = activity["deliveries"]
            assert sent["status"] == expected and sent["code"] == 11232
            assert book.status(sent["batch"])["status"] == expected
