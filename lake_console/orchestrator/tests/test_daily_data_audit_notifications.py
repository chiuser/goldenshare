import fcntl
import json
import re
from contextlib import closing
from datetime import date, datetime, timedelta
from http.client import IncompleteRead
from io import BytesIO

import dagster as dg
import pytest
from dagster._core.test_utils import freeze_time

from orchestrator.defs.daily_data_audit import registry
from orchestrator.defs.notifications import feishu
from orchestrator.defs.notifications.feishu import CardReceipt, classify_card_receipt
from orchestrator.maintenance import audit_notification_source as source
from orchestrator.maintenance import daily_data_audit_notifications as notifications
from orchestrator.maintenance.audit_notification_cards import asset_notice, build_card
from orchestrator.maintenance.audit_notification_ledger import (
    DeliveryLedger,
    open_ledger,
)
from orchestrator.maintenance.audit_notification_source import (
    ReportRead,
    validate_report,
)

DAY = date(2026, 12, 11)
MONDAY = date(2026, 12, 14)
SSE = {
    date(2026, 12, 10): True,
    DAY: True,
    date(2026, 12, 12): False,
    date(2026, 12, 13): False,
    MONDAY: True,
    date(2026, 12, 15): True,
}
NOW = datetime.fromisoformat("2026-12-12T00:10:00+08:00")
SZ = "raw_tushare_sz_daily_info"
ETF = "silver_etf_daily"
ACCEPTED = CardReceipt("accepted", 0)


def _no_publications(*_args):
    return set()


def _row(day, key, status, *, update="updated", reason="check_passed", message="已核验"):
    return {
        "scope": {"business_date": day.isoformat(), "asset_key": key},
        "dataset_name": key,
        "observed_at": NOW.isoformat(),
        "update": {"status": update, "deadline_at": NOW.isoformat(), "reason": {"code": reason, "message": message}},
        "completeness": {
            "status": status, "reason": {"code": reason, "message": message},
            "components": [], "expected_count": 10, "actual_count": 8, "missing_count": 2,
        },
    }


def _ready(day, version, *rows):
    generated = f"2026-12-12T00:{version:02}:00+08:00"
    report = {
        "schema_version": 1, "business_date": day.isoformat(),
        "generated_at": generated, "observed_at": generated, "rows": list(rows),
    }
    validate_report(report, day)
    return ReportRead("ready", f"{day}-{version}", report)


def _round(ledger, reports, *, now=NOW, queried=None, verify_overdue=_no_publications):
    def fetch(day, known):
        if queried is not None:
            queried.append(day)
        report = reports[day]
        if known and known == report.run_id:
            return ReportRead("unchanged", known)
        return report

    return notifications.prepare_round(ledger, now, DAY, lambda _: SSE, fetch, verify_overdue=verify_overdue)


def _deliver(ledger, selections, receipt=ACCEPTED):
    sent = []

    def send(_url, body):
        sent.append(json.loads(body)["card"])
        return receipt

    notifications.deliver_round(ledger, selections, "unused", "fixture-secret", send=send)
    return sent


def _title(card):
    return card["header"]["title"]["content"]


def _card_text(card, day=DAY):
    assert set(card) == {"schema", "header", "body"}
    assert card["header"]["subtitle"]["content"] == f"业务日 {day} · 财势乾坤数据审计"
    elements = card["body"]["elements"]

    def collect(elements):
        for item in elements:
            assert not {"action", "behaviors", "multi_url"} & item.keys()
            assert item["tag"] in {"div", "markdown", "column_set", "hr"}
            if item["tag"] == "column_set":
                for column in item["columns"]:
                    assert not {"action", "behaviors", "multi_url"} & column.keys()
                    yield from collect(column["elements"])
            elif item["tag"] == "markdown":
                assert "<link" not in item["content"]
                yield re.sub(r"\\(.)", r"\1", item["content"]).strip("*")
            elif item["tag"] == "div":
                assert item["text"]["tag"] == "plain_text"
                yield item["text"]["content"]

    return list(collect(elements))


def _info_columns(card):
    panel, = [item for item in card["body"]["elements"] if item["tag"] == "column_set"]
    return [[element["text"]["content"] for element in col["elements"]] for col in panel["columns"]]


def test_combines_new_asset_issues_and_deduplicates_versions(tmp_path):
    rows = [
        _row(DAY, SZ, "pending", update="overdue"),
        _row(DAY, ETF, "gap"),
        _row(DAY, "raw_tushare_dc_index", "pending", reason="manual_review"),
        _row(DAY, "raw_tushare_stk_nineturn", "gap"),
        _row(DAY, "raw_szse_security_category_statistics", "pending", update="overdue"),
    ]
    with closing(open_ledger(tmp_path / "delivery.sqlite3")) as conn:
        ledger = DeliveryLedger(conn)
        first, = _round(ledger, {DAY: _ready(DAY, 11, *rows)})
        assert {item["asset"] for item in first[1]} == {SZ, ETF, "raw_tushare_dc_index"}
        card, = _deliver(ledger, [first])
        assert _title(card) == "同日异常汇总"
        assert _card_text(card)[:7] == [
            "3 项需要处理", '<text_tag color="orange">超期未更新</text_tag>', SZ,
            '<text_tag color="red">确认缺口</text_tag>', ETF,
            '<text_tag color="blue">待人工确认</text_tag>', "raw_tushare_dc_index",
        ]
        assert not _round(ledger, {DAY: _ready(DAY, 12, *rows)})


def test_overdue_batch_resumes_when_evidence_is_available_and_omits_already_published(tmp_path):
    daily, member = "silver_dc_daily", "silver_dc_member"
    snapshot = {DAY: _ready(
        DAY, 11, _row(DAY, daily, "pending", update="overdue"),
        _row(DAY, member, "pending", update="overdue"), _row(DAY, ETF, "gap"),
    )}

    def verified(day, calendar, now, keys):
        assert day == DAY and calendar[day] is True and now == NOW
        assert keys == {daily, member}
        return {daily}

    path = tmp_path / "ledger.sqlite3"
    with closing(open_ledger(path)) as conn:
        ledger = DeliveryLedger(conn)
        assert not _round(ledger, snapshot, verify_overdue=lambda *_: None)
        saved, = ledger.batches(DAY.isoformat())
        assert saved["attempts"] == 0
    with closing(open_ledger(path)) as conn:
        ledger = DeliveryLedger(conn)
        delivery, = _round(ledger, snapshot, verify_overdue=verified)
        assert delivery[0]["id"] == saved["id"]
        assert {entry["asset"] for entry in delivery[1]} == {ETF, member}
        card, = _deliver(ledger, [delivery])
        assert _card_text(card)[0] == "2 项需要处理"
        refreshed = {DAY: _ready(
            DAY, 12, _row(DAY, daily, "complete"), _row(DAY, member, "complete"), _row(DAY, ETF, "gap"),
        )}
        restored, = _deliver(ledger, _round(ledger, refreshed))
        assert _title(restored) == "已恢复"
        assert _card_text(restored)[0].startswith(member)


def test_publication_recheck_uses_actual_event_cutoff_and_partition(tmp_path, monkeypatch):
    daily, member = "silver_dc_daily", "silver_dc_member"
    with dg.DagsterInstance.local_temp(str(tmp_path), overrides={"telemetry": {"enabled": False}}) as instance:
        with freeze_time(NOW - timedelta(minutes=2)):
            instance.report_runless_asset_event(dg.AssetMaterialization(daily, partition="2026-12-10"))
            instance.report_runless_asset_event(dg.AssetMaterialization(member, partition=DAY.isoformat()))
        with freeze_time(NOW + timedelta(minutes=2)):
            instance.report_runless_asset_event(dg.AssetMaterialization(ETF, partition=DAY.isoformat()))

        class EventEngine:
            def connect(self):
                return instance.event_log_storage.index_connection()

            def dispose(self):
                pass

        def connect(_url, *, isolation_level, connect_args):
            assert isolation_level == "AUTOCOMMIT"
            assert connect_args == {
                "connect_timeout": 3, "options": "-c default_transaction_read_only=on -c statement_timeout=3000",
            }
            return EventEngine()

        monkeypatch.setattr(source, "local_dagster_postgres_config", lambda *_: (tmp_path, "fixture"))
        monkeypatch.setattr(source, "create_engine", connect)
        keys = {daily, member, ETF}
        assert source.read_overdue_publications(DAY, SSE, NOW, keys) == {member}
        assert source.read_overdue_publications(DAY, SSE, NOW + timedelta(minutes=3), keys) == {member, ETF}


def test_monthly_publication_recheck_requires_all_expected_partitions(tmp_path, monkeypatch):
    # A two-index catalog isolates partial delivery within one natural month.
    day = date(2026, 12, 31)
    index = registry.INDEX_WEIGHT_ASSET
    monkeypatch.setattr(registry, "index_weight_indices", lambda: {"000001.SH": "2019-12", "000300.SH": "2019-12"})
    as_of = datetime.fromisoformat("2027-01-07T00:10:00+08:00")
    calendar = {day: True}
    with dg.DagsterInstance.local_temp(str(tmp_path), overrides={"telemetry": {"enabled": False}}) as instance:
        class EventEngine:
            def connect(self):
                return instance.event_log_storage.index_connection()

            def dispose(self):
                pass

        monkeypatch.setattr(source, "local_dagster_postgres_config", lambda *_: (tmp_path, "fixture"))
        monkeypatch.setattr(source, "create_engine", lambda *_args, **_kwargs: EventEngine())
        with freeze_time(as_of - timedelta(minutes=1)):
            instance.report_runless_asset_event(dg.AssetMaterialization(index, partition="000001.SH__2026-12"))
            assert source.read_overdue_publications(day, calendar, as_of, {index}) == set()
            instance.report_runless_asset_event(dg.AssetMaterialization(index, partition="000300.SH__2026-12"))
            assert source.read_overdue_publications(day, calendar, as_of, {index}) == {index}


def test_old_day_recovery_survives_exit_after_issue_closed(tmp_path):
    path = tmp_path / "delivery.sqlite3"
    later = datetime.fromisoformat("2026-12-15T00:10:00+08:00")
    healthy = {
        DAY: _ready(DAY, 12, _row(DAY, SZ, "complete")),
        MONDAY: _ready(MONDAY, 12, _row(MONDAY, SZ, "complete")),
    }
    with closing(open_ledger(path)) as conn:
        ledger = DeliveryLedger(conn)
        alerts = _round(ledger, {DAY: _ready(DAY, 11, _row(DAY, SZ, "pending", update="overdue"))})
        overdue, = _deliver(ledger, alerts)
        assert _title(overdue) == "超期未更新"
        assert _info_columns(overdue) == [["交付截止", "12-12 00:10"], ["核查时间", "12-12 00:10"]]
        recovery, = _round(ledger, healthy, now=later)
        assert ledger.current_issue(DAY.isoformat(), SZ) is None
        recovery_id = recovery[0]["id"]
        assert ledger.status(recovery_id)["status"] == "pending"
    with closing(open_ledger(path)) as conn:
        ledger = DeliveryLedger(conn)
        dates = []
        retry, = _round(ledger, healthy, now=later, queried=dates)
        assert dates == [MONDAY, DAY]
        assert retry[0]["id"] == recovery_id
        restored, = _deliver(ledger, [retry])
        assert _title(restored) == "已恢复"
        assert _card_text(restored)[0] == SZ
        assert _info_columns(restored) == [["复验时间", "12-12 00:12"], ["当前状态", "已更新 · 齐备"],
                                          ["原提醒", "超期未更新"]]
        assert not _round(ledger, healthy, now=later)


def test_round_limits_old_date_rotation_and_special_delivery_scopes(tmp_path):
    today = date(2026, 12, 3)
    latest, etf_day, month = date(2026, 12, 2), date(2026, 12, 1), date(2026, 11, 30)
    first_old, second_old = date(2026, 11, 26), date(2026, 11, 27)
    calendar = dict.fromkeys((latest, etf_day, month, first_old, second_old), True)
    queries = []

    def fetch(day, _known):
        queries.append(day)
        return ReportRead("not_generated", diagnosis="未提交")

    with closing(open_ledger(tmp_path / "ledger.sqlite3")) as conn:
        ledger = DeliveryLedger(conn)
        with conn:
            # Both older dates contain an existing issue. Neither is part of the routine delivery dates.
            ledger.open_issue(first_old.isoformat(), ETF, "gap", "old-a")
            ledger.open_issue(second_old.isoformat(), ETF, "gap", "old-b")
        now = datetime(2026, 12, 3, 0, 10, tzinfo=registry.SHANGHAI)
        scopes = notifications._scopes(ledger, today, first_old, calendar)
        assert scopes == {latest: None, etf_day: {registry.ETF_SHARE_SIZE}, month: {registry.INDEX_WEIGHT_ASSET},
                          first_old: set()}
        first, = notifications.prepare_round(ledger, now, first_old, lambda _: calendar, fetch,
                                             verify_overdue=_no_publications)
        assert first[0]["day"] == latest.isoformat()
        assert queries == [latest, etf_day, month, first_old]
        queries.clear()
        notifications.prepare_round(ledger, now.replace(minute=20), first_old, lambda _: calendar, fetch,
                                    verify_overdue=_no_publications)
        assert queries == [latest, etf_day, month, second_old]


def test_report_unavailable_then_missing_and_readable(tmp_path):
    unknown = ReportRead("unavailable", diagnosis="本机 DG 查询失败")
    absent = ReportRead("not_generated", diagnosis="排队中")
    ready = _ready(DAY, 11, _row(DAY, SZ, "complete"))
    with closing(open_ledger(tmp_path / "ledger.sqlite3")) as conn:
        ledger = DeliveryLedger(conn)
        assert not _round(ledger, {DAY: unknown}, now=NOW.replace(minute=9))
        first, = _deliver(ledger, _round(ledger, {DAY: unknown}))
        assert _title(first) == "日报暂无法核实"
        assert _card_text(first)[:2] == ["暂时读不到当日日报", "本机 DG 查询失败"]
        assert _info_columns(first) == [["核查时间", "12-12 00:10"]]
        assert not _round(ledger, {DAY: unknown})
        second, = _deliver(ledger, _round(ledger, {DAY: absent}))
        assert _title(second) == "日报未生成"
        assert _card_text(second)[:2] == ["尚未找到当日日报", "排队中"]
        assert not _round(ledger, {DAY: unknown})
        restored, = _deliver(ledger, _round(ledger, {DAY: ready}))
        assert _title(restored) == "已恢复"
        assert "日报已生成" in json.dumps(restored, ensure_ascii=False)
        assert not _round(ledger, {DAY: unknown})


def test_explicit_rate_limit_is_retried_once_and_ambiguous_send_is_never_retried(tmp_path):
    snapshot = {DAY: _ready(DAY, 11, _row(DAY, ETF, "gap"))}
    with closing(open_ledger(tmp_path / "ledger.sqlite3")) as conn:
        ledger = DeliveryLedger(conn)
        first, = _round(ledger, snapshot)
        batch_id = first[0]["id"]
        _deliver(ledger, [first], CardReceipt("retryable", 11232))
        second, = _round(ledger, snapshot)
        assert second[0]["id"] == batch_id
        _deliver(ledger, [second], CardReceipt("retryable", 11232))
        assert ledger.status(batch_id)["attempts"] == 2
        assert ledger.status(batch_id)["status"] == "rejected"
        assert not _round(ledger, snapshot)
        fresh = {DAY: _ready(DAY, 12, _row(DAY, SZ, "pending", update="overdue"))}
        pending, = _round(ledger, fresh)
        unknown = pending[0]["id"]
        with conn:
            ledger.sending(unknown, NOW.isoformat())

        def calendar_unavailable(_day):
            raise OSError("calendar unavailable after restart")

        assert not notifications.prepare_round(ledger, NOW, DAY, calendar_unavailable, verify_overdue=_no_publications)
        assert ledger.status(unknown)["status"] == "indeterminate"
        assert ledger.status(unknown)["attempts"] == 1
        assert not _round(ledger, fresh)


def test_pending_batch_is_updated_to_current_evidence_then_canceled_when_obsolete(tmp_path):
    with closing(open_ledger(tmp_path / "ledger.sqlite3")) as conn:
        ledger = DeliveryLedger(conn)
        first, = _round(ledger, {DAY: _ready(DAY, 11, _row(DAY, ETF, "gap"))})
        current = _ready(DAY, 12, _row(DAY, ETF, "gap", message="最新日报更正了缺口"))
        queued, = _round(ledger, {DAY: current})
        assert queued[0]["id"] == first[0]["id"]
        assert "最新日报更正了缺口" in queued[1][0]["text"]
        assert conn.execute("SELECT summary_run_id FROM member").fetchone()[0] == current.run_id
        assert not _round(ledger, {DAY: _ready(DAY, 13, _row(DAY, ETF, "complete"))})
        assert ledger.status(first[0]["id"])["status"] == "canceled"


def test_paused_asset_retracts_a_pending_notice_without_recovery(tmp_path, monkeypatch):
    report = _ready(DAY, 11, _row(DAY, ETF, "gap"))
    with closing(open_ledger(tmp_path / "ledger.sqlite3")) as conn:
        ledger = DeliveryLedger(conn)
        alert, = _round(ledger, {DAY: report})
        monkeypatch.setitem(registry.AUDIT_PAUSE_PERIODS, ETF, (DAY, None))
        assert not _round(ledger, {DAY: report})
        assert ledger.status(alert[0]["id"])["status"] == "canceled"
        assert ledger.current_issue(DAY.isoformat(), ETF) is None


def test_once_without_wealth_origin_sends_signed_text_card_and_records_receipt(tmp_path, monkeypatch, capsys):
    # The event and identifying fields come from the daily summary job's output metadata.
    row = _row(DAY, ETF, "gap", message="缺两只")
    row.update(dataset_name="ETF 日线", layer="silver")
    row["scope"]["frequency"] = "日更"
    snapshot = _ready(DAY, 11, row)
    queries = []
    sent_batches = []

    def dg_response(query, variables, deadline):
        queries.append((query, deadline))
        if query == source._RUNS:
            assert variables["filter"]["statuses"] == ["SUCCESS"]
            return {"runsOrError": {"__typename": "Runs", "results": [{"runId": snapshot.run_id}]}}
        assert variables == {"id": snapshot.run_id}
        return {"logsForRun": {"events": [{
            "stepKey": "generate_data_audit_summary",
            "metadataEntries": [{"label": "data_audit_summary", "jsonString": json.dumps(snapshot.report)}],
        }]}}

    class Reply(BytesIO):
        status = 200

    class FeishuTransport:
        def open(self, request, *, timeout):
            assert request.full_url == "https://open.feishu.cn/open-apis/bot/v2/hook/fixture"
            assert timeout == 5
            payload = json.loads(request.data)
            assert payload["msg_type"] == "interactive"
            assert payload["sign"] and payload["timestamp"].isdigit()
            card = payload["card"]
            assert card["schema"] == "2.0"
            assert _title(card) == "确认缺口"
            text = _card_text(card)
            assert text[:2] == ["ETF 日线 · Silver · 日更", "缺两只"]
            assert _info_columns(card) == [["10", "应有"], ["8", "实有"], ["2", "已确认缺少"]]
            batch_label = text[-1]
            sent_batches.append(batch_label.removeprefix("批次 "))
            return Reply(b'{"code":0}')

    class AuditClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW.astimezone(tz)

    monkeypatch.setattr(source, "_query", dg_response)
    monkeypatch.setattr(feishu.request, "build_opener", lambda *_: FeishuTransport())
    monkeypatch.setattr(notifications, "datetime", AuditClock)
    monkeypatch.setattr(notifications, "STATE_DIR", tmp_path)
    monkeypatch.setattr(notifications, "read_calendar", lambda _root, _day, **_settings: SSE)
    monkeypatch.delenv("GOLDENSHARE_DATA_AUDIT_WEB_ORIGIN", raising=False)
    monkeypatch.setenv("GOLDENSHARE_DATA_AUDIT_FEISHU_WEBHOOK_URL", "https://open.feishu.cn/open-apis/bot/v2/hook/fixture")
    monkeypatch.setenv("GOLDENSHARE_DATA_AUDIT_FEISHU_WEBHOOK_SECRET", "fixture-secret")
    monkeypatch.setenv("GOLDENSHARE_DATA_AUDIT_NOTIFY_START_DATE", DAY.isoformat())
    monkeypatch.setattr("sys.argv", ["audit-notifications", "--once"])
    assert notifications.main() == 0
    assert len(queries) == 2 and queries[0][1] == queries[1][1]
    assert json.loads(capsys.readouterr().out) == {"processed_batches": 1}
    batch_id, = sent_batches
    monkeypatch.setattr("sys.argv", ["audit-notifications", "--status", batch_id])
    assert notifications.main() == 0
    status = json.loads(capsys.readouterr().out)
    assert (status["status"], status["receipt_code"], status["attempts"]) == ("accepted", 0, 1)


def test_oversized_card_keeps_total_and_local_review_note_and_incomplete_reply_is_ambiguous(monkeypatch):
    members = [{"asset": key, "kind": "gap", "text": "缺" * 4_000} for key in (ETF, SZ)]
    body = notifications._body("fixture-secret", {"day": DAY.isoformat(), "category": "alerts", "id": "test"},
                               members, 1797000000)
    assert len(body) <= feishu.WEBHOOK_BODY_LIMIT
    card = json.loads(body)["card"]
    text = _card_text(card)
    assert text[0] == "2 项需要处理"
    assert "其余 1 项见本机数据审计" in text

    class IncompleteTransport:
        def open(self, _request, *, timeout):
            assert timeout == 5
            raise IncompleteRead(b'{"code":')

    monkeypatch.setattr(feishu.request, "build_opener", lambda *_: IncompleteTransport())
    result = feishu.send_signed_card("https://open.feishu.cn/open-apis/bot/v2/hook/fixture", body)
    assert result == CardReceipt("indeterminate")


def test_preview_does_not_open_ledger_or_transport(tmp_path, monkeypatch, capsys):
    input_path = tmp_path / "report.json"
    input_path.write_text(json.dumps(_ready(DAY, 11, _row(DAY, ETF, "gap")).report))
    monkeypatch.setattr(notifications, "STATE_DIR", tmp_path)
    monkeypatch.setattr(notifications, "read_calendar", lambda _root, _day, **_settings: SSE)
    monkeypatch.delenv("GOLDENSHARE_DATA_AUDIT_WEB_ORIGIN", raising=False)
    monkeypatch.delenv("GOLDENSHARE_DATA_AUDIT_FEISHU_WEBHOOK_URL", raising=False)
    monkeypatch.delenv("GOLDENSHARE_DATA_AUDIT_FEISHU_WEBHOOK_SECRET", raising=False)
    monkeypatch.setattr("sys.argv", ["audit-notifications", "--preview", str(input_path)])
    assert notifications.main() == 0
    card, = json.loads(capsys.readouterr().out)
    assert _title(card) == "确认缺口"
    assert _card_text(card)[-1] == "批次 preview"
    assert set(tmp_path.iterdir()) == {input_path}


def test_manual_review_shows_known_board_changes_and_legacy_notice_stays_readable():
    row = _row(DAY, "raw_tushare_dc_index", "pending", reason="manual_review", message="板块名单有变化")
    row["board_review"] = {"state": "pending", "reference": {"business_date": "2026-12-10"},
                           "added": [{"code": "BK01"}, {"code": "BK02"}], "removed": [{"code": "BK03"}]}
    notice = asset_notice(row, "manual_review")
    card = build_card(str(DAY), "alerts", "board", [{"kind": "manual_review", "text": notice.encode()}])
    assert card["header"]["template"] == "blue"
    assert _info_columns(card) == [["+2", "新增板块"], ["−1", "移除板块"]]
    payload = {"kind": "recovered", "text": "深圳市场每日交易概况 · Raw｜已复验\n2026-12-12T00:20:00+08:00"}
    restored = build_card(str(DAY), "recovery", "old", [payload])
    assert _card_text(restored)[:2] == ["深圳市场每日交易概况 · Raw｜已复验", "2026-12-12T00:20:00+08:00"]


def test_second_poll_leaves_locked_ledger_untouched(tmp_path, monkeypatch):
    monkeypatch.setattr(notifications, "STATE_DIR", tmp_path)
    monkeypatch.setenv("GOLDENSHARE_DATA_AUDIT_FEISHU_WEBHOOK_URL", "https://open.feishu.cn/open-apis/bot/v2/hook/fixture")
    monkeypatch.setenv("GOLDENSHARE_DATA_AUDIT_FEISHU_WEBHOOK_SECRET", "fixture-secret")
    monkeypatch.setenv("GOLDENSHARE_DATA_AUDIT_NOTIFY_START_DATE", DAY.isoformat())
    monkeypatch.setattr("sys.argv", ["audit-notifications", "--once"])
    with (tmp_path / "poll.lock").open("a") as first:
        fcntl.flock(first, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert notifications.main() == 0
        assert list(tmp_path.iterdir()) == [tmp_path / "poll.lock"]


@pytest.mark.parametrize(("status", "payload", "expected"), [
    (200, b'{"code":0}', "accepted"),
    (200, b'{"code":11232}', "retryable"),
    (200, b'{"code":19021}', "rejected"),
    (200, b'{"code":false}', "indeterminate"),
    (200, b'{}', "indeterminate"),
    (500, b'{"code":0}', "indeterminate"),
])
def test_strict_feishu_receipt(status, payload, expected):
    assert classify_card_receipt(status, payload).status == expected


def test_dg_reader_separates_missing_from_corrupt_or_unreachable(monkeypatch):
    def respond(query, variables, _deadline):
        if query == source._RUNS:
            assert variables["filter"]["tags"] == [{"key": "audit/business_date", "value": DAY.isoformat()}]
            return {"runsOrError": {"__typename": "Runs", "results": []}}
        raise AssertionError("No event scan for a missing run")

    monkeypatch.setattr(source, "_query", respond)
    assert source.read_report(DAY, None) == ReportRead("not_generated", diagnosis="未提交")

    def corrupt(query, _variables, _deadline):
        if query == source._RUNS:
            return {"runsOrError": {"__typename": "Runs", "results": [{"runId": "example", "status": "SUCCESS"}]}}
        return {"logsForRun": {"events": []}}

    monkeypatch.setattr(source, "_query", corrupt)
    assert source.read_report(DAY, None).state == "unavailable"
    assert source.read_report(DAY, "example").state == "unchanged"

    def failed(*_args):
        raise TimeoutError

    monkeypatch.setattr(source, "_query", failed)
    assert source.read_report(DAY, None).state == "unavailable"
