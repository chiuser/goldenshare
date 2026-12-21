import fcntl
import json
import re
from contextlib import closing
from datetime import date, datetime, timedelta
from http.client import IncompleteRead
from io import BytesIO
from uuid import uuid4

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
from tests import test_daily_data_audit_adj_factor_revision as producer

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


def _no_publications(_day, _calendar, _now, keys):
    return dict.fromkeys(keys, "unpublished")


def _all_published(_day, _calendar, _now, keys):
    return dict.fromkeys(keys, "published")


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
        return {daily: "published", member: "unpublished"}

    path = tmp_path / "ledger.sqlite3"
    with closing(open_ledger(path)) as conn:
        ledger = DeliveryLedger(conn)
        gap, = _round(ledger, snapshot, verify_overdue=lambda *args: dict.fromkeys(args[-1], "unverified"))
        card, = _deliver(ledger, [gap])
        assert _card_text(card)[0] == ETF
        saved, = ledger.batches(DAY.isoformat())
        assert saved["attempts"] == 0 and saved["id"] != gap[0]["id"]
    with closing(open_ledger(path)) as conn:
        ledger = DeliveryLedger(conn)
        delivery, = _round(ledger, snapshot, verify_overdue=verified)
        assert delivery[0]["id"] == saved["id"]
        assert [entry["asset"] for entry in delivery[1]] == [member]
        card, = _deliver(ledger, [delivery])
        assert _card_text(card)[0] == member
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
        assert source.read_overdue_publications(DAY, SSE, NOW, keys) == {
            daily: "unpublished", member: "published", ETF: "unpublished",
        }
        assert source.read_overdue_publications(DAY, SSE, NOW + timedelta(minutes=3), keys) == {
            daily: "unpublished", member: "published", ETF: "published",
        }

        # Only the notification reader loses the SZ binding. The report still covers all three assets.
        snapshot = {DAY: _ready(DAY, 1, *(
            _row(DAY, key, "pending", update="overdue") for key in (daily, member, SZ)
        ))}
        requests = []
        read_events = source.load_publication_evidence

        def read(connection, targets, day, now):
            requests.append({(t.asset_key, t.partition) for t in targets})
            return read_events(connection, targets, day, now)

        monkeypatch.setattr(source, "load_publication_evidence", read)
        monkeypatch.setattr(source, "targets_for_day", lambda *args: [
            t for t in registry.targets_for_day(*args) if t.asset_key != SZ
        ])
        with closing(open_ledger(tmp_path / "mixed.sqlite3")) as conn:
            book = DeliveryLedger(conn)
            selections = _round(book, snapshot, verify_overdue=source.read_overdue_publications)
            assert requests == [{(daily, str(DAY)), (member, str(DAY))}]
            card, = _deliver(book, selections)
            assert _card_text(card)[0] == daily
            held, = book.batches(str(DAY))
            assert [m["asset"] for m in book.members(held["id"])] == [SZ]
            assert book.current_issue(str(DAY), member)["status"] == "open"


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
            assert source.read_overdue_publications(day, calendar, as_of, {index}) == {index: "unpublished"}
            instance.report_runless_asset_event(dg.AssetMaterialization(index, partition="000300.SH__2026-12"))
            assert source.read_overdue_publications(day, calendar, as_of, {index}) == {index: "published"}
            read_events = source.load_publication_evidence

            def missing_partition(*args):
                evidence = read_events(*args)
                del evidence[index, "000300.SH__2026-12"]
                return evidence

            monkeypatch.setattr(source, "load_publication_evidence", missing_partition)
            assert source.read_overdue_publications(day, calendar, as_of, {index}) == {index: "unverified"}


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


@pytest.mark.parametrize("retry", [False, True])
def test_mapping_follow_up_removes_only_resolved_pending_members(tmp_path, monkeypatch, retry):
    key = "silver_dc_concept_classification"
    row = _row(DAY, key, "pending", update="not_required", reason="manual_review")
    row["completeness"]["samples"] = [{"ts_code": code} for code in ("BK1683.DC", "BK1771.DC")]
    old = _ready(DAY, 11, row, _row(DAY, ETF, "gap"))
    # Simulate the read-only verifier. Actual event binding is covered by the snapshot test.
    progress = {"status": "partial", "message": "仍待分类 BK1771.DC", "remaining_codes": ["BK1771.DC"]}
    monkeypatch.setattr(notifications, "verify_mapping", lambda original, now: {**original, "mapping_follow_up": progress})
    with closing(open_ledger(tmp_path / "ledger.sqlite3")) as conn:
        ledger = DeliveryLedger(conn)
        first, = _round(ledger, {DAY: old})
        text = next(m["text"] for m in first[1] if m["asset"] == key)
        assert "BK1771.DC" in text and "BK1683.DC" not in text
        if retry:
            _deliver(ledger, [first], CardReceipt("retryable", 11232))
        progress = {"status": "resolved", "message": "已全部解决", "remaining_codes": []}
        snapshot = old if retry else _ready(DAY, 12, {**row, "mapping_follow_up": progress}, old.report["rows"][1])
        if not retry:
            monkeypatch.setattr(notifications, "verify_mapping", lambda *_: pytest.fail("already resolved"))
        remaining, = _round(ledger, {DAY: snapshot})
        assert [m["asset"] for m in remaining[1]] == [ETF]
        assert ledger.current_issue(DAY.isoformat(), key) is None
        _deliver(ledger, [remaining])
        assert not _round(ledger, {DAY: snapshot})


def test_mapping_verification_outage_holds_only_mapping_until_retry(tmp_path, monkeypatch):
    key = "silver_dc_concept_classification"
    row = _row(DAY, key, "pending", update="not_required", reason="manual_review")
    old = _ready(DAY, 11, row, _row(DAY, ETF, "gap"))
    monkeypatch.setattr(notifications, "verify_mapping", lambda *_: None)
    with closing(open_ledger(tmp_path / "ledger.sqlite3")) as conn:
        ledger = DeliveryLedger(conn)
        first, = _round(ledger, {DAY: old})
        assert [m["asset"] for m in first[1]] == [ETF]
        _deliver(ledger, [first])
        monkeypatch.setattr(notifications, "verify_mapping", lambda *_: row)
        second, = _round(ledger, {DAY: old})
        assert [m["asset"] for m in second[1]] == [key]
        _deliver(ledger, [second])
        resolved = {**row, "mapping_follow_up": {"status": "resolved", "remaining_codes": []}}
        assert not _round(ledger, {DAY: _ready(DAY, 12, resolved, old.report["rows"][1])})
        assert ledger.current_issue(DAY.isoformat(), key) is None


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


@pytest.mark.parametrize("category", ["alerts", "recovery"])
@pytest.mark.parametrize(("total", "visible", "element_count"), [
    (32, 32, 200), (33, 31, 196), (38, 31, 196), (154, 31, 196),
])
def test_card_limits_count_nested_text_and_the_omission_line(category, total, visible, element_count):
    # LLD §17. 8 fixed tags + 6 per summary row + 2 for an omission note.
    # The 18 December failed batch had 38 members, small enough in bytes alone.
    batch = {"id": "d7ab6324d5364158", "day": DAY.isoformat(), "category": category}
    kind = "recovered" if category == "recovery" else "overdue"
    members = [{"kind": kind, "text": f"数据集{i:03}"} for i in range(total)]
    body = notifications._body("fixture", batch, members, 1797000000)
    assert len(body) <= 20_000
    assert body.count(b'"tag":') == element_count
    lines = _card_text(json.loads(body)["card"])
    assert lines[0] == f"{total} 项" + ("已恢复" if category == "recovery" else "需要处理")
    assert [t for t in lines if t.startswith("数据集")] == [f"数据集{i:03}" for i in range(visible)]
    assert [t for t in lines if t.startswith("其余")] == (
        [f"其余 {total - visible} 项见本机数据审计"] if visible < total else []
    )
    assert len(members) == total


def test_card_byte_limit_can_bind_before_the_element_limit():
    members = [{"kind": "gap", "text": "汉" * 3000} for _ in range(3)]
    body = notifications._body("fixture", {"day": DAY.isoformat(), "category": "alerts", "id": "test"},
                               members, 1797000000)
    assert len(body) <= 20_000
    assert "其余 1 项见本机数据审计" in _card_text(json.loads(body)["card"])


def test_preview_honors_same_component_limit_as_delivery(tmp_path, monkeypatch):
    keys = [t.asset_key for t in registry.targets_for_day(DAY, SSE) if not t.excluded_reason][:38]
    path = tmp_path / "report.json"
    path.write_text(json.dumps(_ready(DAY, 11, *[_row(DAY, k, "gap") for k in keys]).report))
    monkeypatch.setattr(notifications, "preview_revisions", lambda *_: [])
    card, = notifications._preview(path, lambda _: SSE)
    assert json.dumps(card).count('"tag":') == 196
    assert "其余 7 项见本机数据审计" in _card_text(card)


def test_failed_card_activity_records_numeric_subcode_without_response_body(tmp_path):
    # Synthetic response using the documented Feishu ext=ErrCode syntax.
    data = b'{"code":11246,"msg":"failed, ext=ErrCode: 11310; ErrMsg: private-text; ErrorValue: 99"}'
    activity = {}
    with closing(open_ledger(tmp_path / "delivery.sqlite3")) as conn:
        ledger = DeliveryLedger(conn)
        keys = [t.asset_key for t in registry.targets_for_day(DAY, SSE) if not t.excluded_reason][:38]
        report = {DAY: _ready(DAY, 11, *[_row(DAY, k, "gap") for k in keys])}
        selection = _round(ledger, report)
        sent_bodies = []

        def sender(_url, body):
            sent_bodies.append(body)
            return classify_card_receipt(200, data)

        notifications.deliver_round(ledger, selection, "unused", "fixture", send=sender, activity=activity)
        sent, = activity["deliveries"]
        assert sent["status"] == "indeterminate" and sent["code"] == 11246
        assert sent["sub_code"] == "11310"
        assert sent["body_bytes"] == len(sent_bodies[0])
        assert sent["elements"] == sent_bodies[0].count(b'"tag":') == 196
        assert len(sent_bodies) == 1 and sent["members"] == 38
        assert {m["asset"] for m in ledger.members(sent["batch"])} == set(keys)
        assert "private-text" not in json.dumps(activity)
        assert keys[0] not in json.dumps(activity)
        assert not _round(ledger, report)
        assert ledger.status(sent["batch"])["receipt_code"] == 11246
    for msg in ("ErrorValue: 11310", "ErrorValue: ext=ErrCode: 12345", "ErrCode: invalid", 42, None):
        assert classify_card_receipt(200, json.dumps({"code": 11246, "msg": msg}).encode()).sub_code is None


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

# §14. Isolated DG fixtures use temporary roots, a private instance and the test provider.
case = producer.case
audit = producer.audit
automatic = producer.automatic
reports = producer.reports
TUESDAY = date(2026, 12, 15)
WEDNESDAY = date(2026, 12, 16)
REVISION = "adj_factor_revision"
TARGET = "2026-12-11"
AUDIT = "adj_factor_revision/audit_failed"


@pytest.fixture
def ledger(tmp_path):
    with closing(open_ledger(tmp_path / "replay.sqlite3")) as db:
        yield DeliveryLedger(db)


def _poll(ledger, latest, *older, queried=None, verify=_no_publications):
    day = date.fromisoformat(latest.report["business_date"])
    by_date = {date.fromisoformat(s.report["business_date"]): s for s in (latest, *older)}
    calendar = {**SSE, TUESDAY: True, WEDNESDAY: True}

    def fetch(requested, known):
        if queried is not None:
            queried.append((requested, known))
        snap = by_date.get(requested)
        if not snap:
            return ReportRead("not_generated")
        return ReportRead("unchanged", known) if known == snap.run_id else snap

    return notifications.prepare_round(
        ledger, datetime.combine(day + timedelta(days=1), NOW.time(), registry.SHANGHAI),
        MONDAY, lambda _: calendar, fetch, verify_overdue=verify,
    )


def _event(day, *, target=TARGET, kind="audit_failed", count=1, hour=10, closed=False, step="recheck"):
    # Literal fields and times from _notices and _target in daily_data_audit/adj_factor_revision.py.
    at = f"{day}T{hour:02}:00:00+08:00"
    return {
        "scope": "target", "date": target, "kind": kind, "step": step, "state": "resolved" if closed else "open",
        "count": 0 if closed else count, "first_seen": "2026-12-14T10:00:00+08:00", "last_processed_at": at,
        "file_status": "verified", "latest_status": "same" if closed else "unverified",
        "reasons": ["value"], "next_steps": [step], "evidence": {"run_id": str(uuid4()), "sha256": "b" * 64},
    }


def _snapshot(day, version, *events, rows=()):
    snap = _ready(day, version, *(rows or [_row(day, ETF, "complete")]))
    snap.report["generated_at"] = f"{day + timedelta(days=1)}T00:{version:02}:00+08:00"
    receipts = {}
    for event in events:
        if event["scope"] == "target":
            receipts.setdefault(event["date"], []).append(event["evidence"])
    snap.report[REVISION] = {
        "version": 1, "status": "not_enabled", "business_date": day.isoformat(),
        "observed_at": snap.report["generated_at"], "notifications": list(events), "current": [], "pending": [],
        "totals": dict.fromkeys(("different", "corrected", "review", "repair_failed", "recheck_pending")),
        "evidence": {"confirmed": {"run_id": str(uuid4()), "sha256": "a" * 64},
                     "receipts": receipts, "attempts": [], "runs": []},
    }
    return snap


def test_revision_real_summary_cross_day_recheck_and_receipt(ledger, reports, automatic):
    _, instance, root, responses, calls = automatic
    target = producer.RECENT
    responses[target] = [producer.NEW, RuntimeError("private"), producer.NEW]

    def read(day):
        report = reports.generate(day)
        validate_report(report, day)
        run = instance.get_runs(filters=dg.RunsFilter(job_name=producer.jobs.SUMMARY_JOB), limit=1)[0]
        return ReportRead("ready", run.run_id, report)

    failed = reports.revise(MONDAY, target_date=target)
    assert not failed.success
    before = read(MONDAY)
    batches = _poll(ledger, before)
    entries = [m for _, members in batches for m in members if m["asset"] == AUDIT]
    assert len(entries) == 1 and entries[0]["day"] == "2026-12-03"
    assert entries[0]["summary_run_id"] == before.run_id
    assert ledger.tracked_assets(MONDAY.isoformat()).isdisjoint({AUDIT})
    assert ledger.next_old_day(date(2026, 12, 1), TUESDAY, {MONDAY}) is None
    # The temporary lake contains no ordinary delivery events. Keep the real large batch,
    # then exercise the normal pre-send withdrawal for independently published assets.
    mixed, = batches
    body = notifications._body("fixture", *mixed, 123)
    assert len(body) <= feishu.WEBHOOK_BODY_LIMIT
    assert any("其余" in text for text in _card_text(json.loads(body)["card"], MONDAY))

    def published(_day, _calendar, _now, keys):
        assert AUDIT not in keys and keys
        return dict.fromkeys(keys, "published")

    alarm, = _poll(ledger, before, verify=published)
    assert alarm[0]["id"] == mixed[0]["id"] and [m["asset"] for m in alarm[1]] == [AUDIT]
    cards = _deliver(ledger, [alarm])
    text = " ".join(t for c in cards for t in _card_text(c, MONDAY))
    assert "文件已修正，只需补复验" in text and "原交易日 2026-12-03" in text
    assert not any(x in text for x in ("private", failed.run_id, before.run_id, "sha256", producer.samples.CATL))
    carry = read(TUESDAY)
    # Only the earlier target has been handled. Tuesday's separate regular
    # plan is missing and must not be resolved by that target's recheck.
    missed, = _poll(ledger, carry, before, verify=published)
    assert [m["asset"] for m in missed[1]] == ["adj_factor_revision/plan/not_run"]
    _deliver(ledger, [missed])
    digest = json.loads((root / failed.run_id / target / "receipt.json").read_bytes())["result"]["difference_sha256"]
    assert reports.revise(TUESDAY, target_date=target, resume_run_id=failed.run_id, difference_sha256=digest).success
    after = read(TUESDAY)
    recovery, = _poll(ledger, after, before, verify=published)
    assert recovery[0]["day"] == TUESDAY.isoformat() and recovery[0]["category"] == "recovery"
    assert recovery[1][0]["issue_id"] == entries[0]["issue_id"]
    assert recovery[1][0]["summary_run_id"] == after.run_id
    assert ledger.current_issue("2026-12-15", "adj_factor_revision/plan/not_run")
    card, = _deliver(ledger, [recovery])
    assert "复查失败已解除" in " ".join(_card_text(card, TUESDAY))
    assert not _poll(ledger, after, before, verify=published)
    assert calls == [target] * 3


def test_revision_quantity_decreases_then_recovers_with_other_date_still_open(ledger):
    first = _snapshot(MONDAY, 1, _event(MONDAY, count=2))
    alarm, = _poll(ledger, first)
    issue_id = alarm[1][0]["issue_id"]
    card, = _deliver(ledger, [alarm])
    assert "2 只" in _card_text(card, MONDAY)
    smaller = _snapshot(TUESDAY, 2, _event(TUESDAY))
    assert not _poll(ledger, smaller, first)
    saved = ledger.revision_issue(TARGET, AUDIT)
    assert saved["id"] == issue_id and saved["summary_run_id"] == smaller.run_id
    assert json.loads(saved["text"])["revision"]["count"] == 1
    assert "2 只" in json.loads(saved["text"])["fields"].values()
    after = _snapshot(TUESDAY, 3, _event(TUESDAY, closed=True, hour=11), _event(TUESDAY, target="2026-11-24"))
    batches = _poll(ledger, after, first)
    assert {b["category"]: [m["day"] for m in ms] for b, ms in batches} == {
        "alerts": ["2026-11-24"], "recovery": [TARGET],
    }
    assert len(_deliver(ledger, batches)) == 2
    assert not _poll(ledger, smaller, first)
    assert not ledger.current_issue(TARGET, AUDIT)


def test_revision_group_order_retain_and_mixed_asset_withdrawal(ledger):
    manual = dict(_event(MONDAY, kind="manual_review", step="review"), reasons=["source_missing"])
    failure = _event(MONDAY, step="prepare", count=None)
    gap = _row(MONDAY, ETF, "gap")
    first = _snapshot(MONDAY, 1, manual, failure, rows=[gap])
    alarm, = _poll(ledger, first)
    assert [m["kind"] for m in alarm[1]] == ["gap", "revision_audit_failed", "revision_manual_review"]
    later = _snapshot(MONDAY, 2, manual, _event(MONDAY, hour=11, closed=True), rows=[gap])
    updated, = _poll(ledger, later)
    assert updated[0]["id"] == alarm[0]["id"]
    assert [m["kind"] for m in updated[1]] == ["gap", "revision_manual_review"]
    card, = _deliver(ledger, [updated])
    assert "股票复权因子待人工核实" in " ".join(_card_text(card, MONDAY))
    retained = dict(_event(MONDAY, kind="manual_review", step="review", closed=True, hour=12),
                    retained=True, reasons=["source_missing"], file_status="not_requested", latest_status="not_requested")
    recovery, = _poll(ledger, _snapshot(MONDAY, 3, retained, rows=[gap]))
    card, = _deliver(ledger, [recovery])
    text = " ".join(_card_text(card, MONDAY))
    assert "按人工决定保留原值" in text and "一致" not in text
    assert len(ledger.open_revisions()) == 0

@pytest.mark.parametrize("defect", ["old", "version", "date", "count", "evidence", "status", "unverified", "missing"])
def test_revision_bad_or_absent_proof_holds_pending_and_preserves_ordinary_alerts(ledger, defect):
    first = _snapshot(MONDAY, 1, _event(MONDAY))
    batch, = _poll(ledger, first)
    invalid = _snapshot(TUESDAY, 2, _event(TUESDAY, closed=True), rows=[_row(TUESDAY, ETF, "gap")])
    section = invalid.report[REVISION]
    if defect == "old":
        del invalid.report[REVISION]
    elif defect == "version":
        section["version"] = 2
    elif defect == "date":
        section["business_date"] = MONDAY.isoformat()
    elif defect == "count":
        section["notifications"][0]["count"] = False
    elif defect == "evidence":
        section["evidence"]["receipts"] = {}
    elif defect == "status":
        section["status"] = "unavailable"
    elif defect == "unverified":
        section["notifications"][0]["state"] = "unverified"
    else:
        section["notifications"] = []
    ordinary, = _poll(ledger, invalid, first)
    assert ordinary[1][0]["asset"] == ETF and len(ordinary[1]) == 1
    assert ledger.status(batch[0]["id"])["status"] == "pending"
    assert ledger.current_issue(TARGET, AUDIT)["summary_run_id"] == first.run_id


def test_revision_old_batch_uses_latest_run_and_original_retry_limit(ledger):
    first = _snapshot(MONDAY, 1, _event(MONDAY, count=2))
    alarm, = _poll(ledger, first)
    _deliver(ledger, [alarm], CardReceipt("retryable", 11232))
    current = _snapshot(TUESDAY, 2, _event(TUESDAY))
    queried = []
    retry, = _poll(ledger, current, first, queried=queried)
    assert queried == [(TUESDAY, None), (MONDAY, None)]
    assert retry[0]["id"] == alarm[0]["id"] and retry[0]["day"] == MONDAY.isoformat()
    assert retry[1][0]["summary_run_id"] == current.run_id
    card, = _deliver(ledger, [retry], CardReceipt("retryable", 11232))
    assert "1 只" in _card_text(card, MONDAY)
    assert ledger.status(retry[0]["id"])["status"] == "rejected"
    assert not _poll(ledger, _snapshot(TUESDAY, 3, _event(TUESDAY, closed=True)), first)


def test_revision_indeterminate_after_exit_cannot_send_or_recover(ledger):
    initial = _snapshot(MONDAY, 1, _event(MONDAY))
    alarm, = _poll(ledger, initial)

    def exit_after_send(*_args):
        raise InterruptedError

    with pytest.raises(InterruptedError):
        notifications.deliver_round(ledger, [alarm], "unused", "fixture", send=exit_after_send)
    assert not _poll(ledger, initial)
    assert ledger.status(alarm[0]["id"])["status"] == "indeterminate"
    assert not _poll(ledger, _snapshot(MONDAY, 2, _event(MONDAY, closed=True, hour=11)))
    assert not ledger.open_revisions()


def _reconcile(ledger, latest, skipped, queried=None):
    def fetch(day, known):
        if queried is not None:
            queried.append((day, known))
        return {WEDNESDAY: latest, TUESDAY: skipped}[day]

    return notifications.reconcile_revision(
        ledger, datetime(2026, 12, 17, 0, 10, tzinfo=registry.SHANGHAI), MONDAY, TUESDAY,
        lambda _: {**SSE, TUESDAY: True, WEDNESDAY: True}, fetch,
    )


def test_revision_directed_old_day_only_resolves_with_latest_report(ledger):
    initial = _snapshot(MONDAY, 1, _event(MONDAY))
    _deliver(ledger, _poll(ledger, initial))
    skipped = _snapshot(TUESDAY, 2, _event(TUESDAY, closed=True), _event(TUESDAY, target="2026-11-24"))
    latest = _snapshot(WEDNESDAY, 3)
    assert not _poll(ledger, latest, skipped)  # ETF-only read cannot release stock revisions.
    assert ledger.current_issue(TARGET, AUDIT)
    broken = _snapshot(WEDNESDAY, 4)
    del broken.report[REVISION]
    assert _reconcile(ledger, broken, skipped)["status"] == "skipped"
    assert ledger.current_issue(TARGET, AUDIT)
    seen = []
    result = _reconcile(ledger, _snapshot(WEDNESDAY, 5), skipped, queried=seen)
    assert seen == [(WEDNESDAY, None), (TUESDAY, None)]
    assert result["status"] == "reconciled"
    found, = ledger.batches(WEDNESDAY.isoformat())
    assert found["category"] == "recovery" and found["id"] == result["issues"][0]["recovery_batch_id"]
    assert not ledger.open_revisions() and ledger.members(found["id"])[0]["summary_run_id"] == skipped.run_id
    retried, = _poll(ledger, _snapshot(WEDNESDAY, 5), skipped)
    assert retried[0]["id"] == found["id"]
    _deliver(ledger, [retried])
    assert _reconcile(ledger, _snapshot(WEDNESDAY, 5), skipped)["status"] == "skipped"


def test_revision_prior_close_cannot_override_a_current_failure(ledger):
    first = _snapshot(MONDAY, 1, _event(MONDAY))
    alarm, = _poll(ledger, first)
    _deliver(ledger, [alarm])
    old = _snapshot(TUESDAY, 2, _event(TUESDAY, closed=True))
    active = _snapshot(WEDNESDAY, 3, _event(WEDNESDAY))
    assert _reconcile(ledger, active, old)["status"] == "pending"
    assert ledger.current_issue(TARGET, AUDIT)["id"] == alarm[1][0]["issue_id"]


def test_revision_recurrence_supersedes_unsent_recovery_and_replayed_alert(ledger):
    initial = _snapshot(MONDAY, 1, _event(MONDAY))
    alarm, = _poll(ledger, initial)
    _deliver(ledger, [alarm])
    settled = _snapshot(TUESDAY, 2, _event(TUESDAY, closed=True))
    recovery, = _poll(ledger, settled, initial)
    stale = _snapshot(TUESDAY, 3, *initial.report[REVISION]["notifications"])
    assert not _poll(ledger, stale, initial)
    reopened = _snapshot(WEDNESDAY, 4, _event(WEDNESDAY))
    next_alarm, = _poll(ledger, reopened, settled)
    assert next_alarm[1][0]["issue_id"] != alarm[1][0]["issue_id"]
    assert ledger.status(recovery[0]["id"])["status"] == "canceled"
    _deliver(ledger, [next_alarm])
    assert not _poll(ledger, reopened, settled)


def test_revision_resolution_before_first_observation_and_same_day_recurrence(ledger):
    first = _snapshot(MONDAY, 1, _event(MONDAY, closed=True, hour=11))
    assert not _poll(ledger, first)
    alarm, = _poll(ledger, _snapshot(MONDAY, 2, _event(MONDAY, hour=12)))
    _deliver(ledger, [alarm])
    again = _snapshot(MONDAY, 3, _event(MONDAY, closed=True, hour=13), _event(MONDAY, hour=14))
    next_alarm, = _poll(ledger, again)
    assert next_alarm[1][0]["issue_id"] != alarm[1][0]["issue_id"]
    assert next_alarm[0]["category"] == "alerts"
    _deliver(ledger, [next_alarm])
    assert not _poll(ledger, _snapshot(MONDAY, 4, *again.report[REVISION]["notifications"]))


def test_revision_rollback_and_never_sent_withdrawal(ledger, monkeypatch):
    first = _snapshot(MONDAY, 1, _event(MONDAY))
    queue = ledger.queue

    def interrupt(*args):
        queue(*args)
        raise InterruptedError

    with monkeypatch.context() as patch:
        patch.setattr(ledger, "queue", interrupt)
        with pytest.raises(InterruptedError):
            _poll(ledger, first)
    assert not ledger.open_revisions() and not ledger.review(MONDAY.isoformat())
    alarm, = _poll(ledger, first)
    settled = _snapshot(TUESDAY, 2, _event(TUESDAY, closed=True))
    assert not _poll(ledger, settled, first)
    assert ledger.status(alarm[0]["id"])["status"] == "canceled"
    assert not ledger.open_revisions() and not ledger.pending_revisions()

def test_revision_real_plan_calendar_resolves_separately_from_two_target_dates(ledger, reports, case, automatic):
    # Missing 26 Nov prevents the 14 Dec plan from identifying either date.
    producer.samples.calendar(case["lake"], date(2026, 12, 23), exclude=[date(2026, 11, 26)])
    assert not reports.revise(MONDAY, "2026-12-14", first_planned_date="2026-12-14").success
    first = ReportRead("ready", "plan", reports.generate(MONDAY))
    alarm, = _poll(ledger, first, verify=_all_published)
    card, = _deliver(ledger, [alarm])
    assert "计划复查日 2026-12-14" in " ".join(_card_text(card, MONDAY))
    assert "未知" in _card_text(card, MONDAY)
    producer.samples.calendar(case["lake"], date(2026, 12, 23))
    automatic[3][TARGET] = [RuntimeError("offline")]
    assert not reports.revise(TUESDAY, "2026-12-14", first_planned_date="2026-12-14").success
    after = ReportRead("ready", "two-targets", reports.generate(TUESDAY))
    batches = _poll(ledger, after, first, verify=_all_published)
    assert {b["category"]: [m["day"] for m in ms] for b, ms in batches} == {
        "recovery": ["2026-12-14"], "alerts": [TARGET, "2026-12-15"],
    }
    assert ledger.current_issue(TARGET, AUDIT)["id"] != alarm[1][0]["issue_id"]
    assert len(_deliver(ledger, batches)) == 2


@pytest.mark.parametrize("existing", [True, False])
def test_revision_plan_moves_only_when_a_single_target_is_bound(ledger, existing):
    # One confirmed target for an earlier plan, based on the DG calendar and receipt formats.
    plan = dict(_event(MONDAY, target=MONDAY.isoformat(), step="calendar", count=None),
                scope="plan", reasons=[], next_steps=["calendar"])
    initial = _snapshot(MONDAY, 1, plan, *([_event(MONDAY)] if existing else []))
    initial.report[REVISION]["evidence"]["confirmed"] = plan["evidence"]
    _deliver(ledger, _poll(ledger, initial))
    issue = ledger.current_issue(MONDAY.isoformat(), REVISION + "/plan/calendar")
    active = ledger.current_issue(TARGET, AUDIT) if existing else issue
    assert not _poll(ledger, _snapshot(MONDAY, 2))
    assert ledger.current_issue(MONDAY.isoformat(), REVISION + "/plan/calendar")
    final = dict(plan, state="resolved", count=0, evidence={"run_id": str(uuid4()), "sha256": "c" * 64})
    pending = _event(TUESDAY, step="prepare", count=None)
    pending["evidence"]["run_id"] = final["evidence"]["run_id"]
    mapped = _snapshot(TUESDAY, 3, final, pending)
    section = mapped.report[REVISION]
    section["evidence"].update(confirmed=final["evidence"], runs=[final["evidence"]["run_id"]], attempts=[{
        "run_id": final["evidence"]["run_id"], "at": "2026-12-15T10:00:00+08:00", "status": "FAILURE",
        "failed_step": "prepare", "planned_date": "2026-12-14", "processing_date": "2026-12-15",
    }])
    section["current"] = [{
        **section["totals"], "trade_date": TARGET, "planned_dates": ["2026-12-14"],
        "history": [{"confirmed": True, "manual": False, "planned_dates": ["2026-12-14"]}],
    }]
    # A specified historical report cannot reassign the plan or touch the target's issue.
    directed = _reconcile(ledger, _snapshot(WEDNESDAY, 4), mapped)
    assert directed["status"] == "pending"
    assert ledger.current_issue(MONDAY.isoformat(), REVISION + "/plan/calendar")["id"] == issue["id"]
    assert bool(ledger.current_issue(TARGET, AUDIT)) == existing
    assert not _poll(ledger, mapped, initial)
    assert not ledger.current_issue(MONDAY.isoformat(), REVISION + "/plan/calendar")
    assert ledger.current_issue(TARGET, AUDIT)["id"] == active["id"]
    assert ledger.last_accepted_kind(issue["id"]) == "revision_audit_failed"


def test_revision_ordinary_waiting_and_automatic_correction_silent(ledger, reports, automatic):
    automatic[3][producer.RECENT] = [producer.NEW, producer.NEW]
    assert reports.revise(MONDAY, target_date=producer.RECENT).success
    actual = reports.generate(MONDAY)
    assert actual[REVISION]["totals"]["corrected"] == 1
    assert not _poll(ledger, ReportRead("ready", "auto", actual), verify=_all_published)
    waiting = _snapshot(MONDAY, 2)
    waiting.report[REVISION]["status"] = "running"
    waiting.report[REVISION]["totals"]["recheck_pending"] = 1
    assert not _poll(ledger, waiting)


def test_revision_missed_regular_plan_alert_only_when_due(ledger, reports):
    def snapshot(day, version, **options):
        skipped = _snapshot(day, version)
        skipped.report[REVISION] = reports.generate(day, **options)[REVISION]
        return skipped

    assert not _poll(ledger, snapshot(MONDAY, 1))
    at = datetime(2026, 12, 15, 0, 13, 59, tzinfo=registry.SHANGHAI)
    assert not _poll(ledger, snapshot(TUESDAY, 2, at=at))
    alert, = _poll(ledger, snapshot(TUESDAY, 3))
    card, = _deliver(ledger, [alert])
    assert "应查未运行" in _card_text(card, TUESDAY)
    assert not _poll(ledger, snapshot(TUESDAY, 4, hour=1))
    assert reports.revise(WEDNESDAY, "2026-12-16").success
    assert not _poll(ledger, snapshot(WEDNESDAY, 5))
    assert ledger.current_issue("2026-12-15", "adj_factor_revision/plan/not_run")


def test_revision_repair_then_recheck_failure_and_proven_group_recovery(ledger):
    problem = dict(_event(MONDAY, kind="repair_failed", step="publish"), file_status="incomplete")
    first = _snapshot(MONDAY, 1, problem)
    card, = _deliver(ledger, _poll(ledger, first))
    assert "文件发布失败" in " ".join(_card_text(card, MONDAY))
    repaired = dict(_event(MONDAY, hour=11, kind="repair_failed", step="publish", closed=True),
                    latest_status="unverified")
    outcome = _snapshot(MONDAY, 2, repaired, _event(MONDAY, hour=11))
    batches = _poll(ledger, outcome)
    sent = {_title(card): " ".join(_card_text(card, MONDAY)) for card in _deliver(ledger, batches)}
    assert "文件修正已核实" in sent["已恢复"] and "复验通过" not in sent["已恢复"]
    assert "文件已修正，只需补复验" in sent["股票复权因子复查失败"]

def test_revision_preview_only_open_groups_and_no_ledger(tmp_path):
    path = tmp_path / "summary.json"
    data = _snapshot(MONDAY, 1, _event(MONDAY, closed=True), _event(MONDAY, target="2026-11-24")).report
    path.write_text(json.dumps(data))
    card, = notifications._preview(path, lambda _: SSE)
    text = " ".join(_card_text(card, MONDAY))
    assert "2026-11-24" in text and "2026-12-11" not in text
    data[REVISION]["notifications"].pop()
    path.write_text(json.dumps(data))
    assert not notifications._preview(path, lambda _: SSE)
    assert list(tmp_path.iterdir()) == [path]


def test_revision_count_unknown_and_confirmed_file_progress_do_not_change_daily_readiness(ledger):
    data = _snapshot(MONDAY, 1, _event(MONDAY, count=None, kind="repair_failed", step="publish"))
    group, = data.report[REVISION]["notifications"]
    group.update(file_status="incomplete", latest_status="not_requested")
    data.report[REVISION]["current"] = [{
        **data.report[REVISION]["totals"], "trade_date": TARGET, "planned_dates": ["2026-12-14"],
        "raw": "replaced", "silver": "not_started",
    }]
    card, = _deliver(ledger, _poll(ledger, data))
    text = " ".join(_card_text(card, MONDAY))
    assert "Raw 已替换待核实，Silver 未开始" in text and "未知" in text
    assert not ledger.tracked_assets(MONDAY.isoformat())


def test_revision_only_releases_confirmed_latest_or_positive_directed_evidence(ledger):
    alarm, = _poll(ledger, _snapshot(MONDAY, 1, _event(MONDAY)))
    _deliver(ledger, [alarm])
    no_change = _snapshot(TUESDAY, 2, _event(TUESDAY, target="2026-11-24"))
    new, = _poll(ledger, no_change)
    assert new[1][0]["day"] == "2026-11-24"
    _deliver(ledger, [new])
    newer = _snapshot(TUESDAY, 3, _event(TUESDAY, hour=12))
    assert not _poll(ledger, newer)
    stale = _snapshot(TUESDAY, 4, _event(TUESDAY, hour=11, closed=True))
    assert not _poll(ledger, stale)
    assert ledger.current_issue(TARGET, AUDIT)["summary_run_id"] == newer.run_id
    assert len(ledger.open_revisions()) == 2


def test_revision_queued_recovery_survives_ledger_reopen(tmp_path):
    path = tmp_path / "resume.sqlite3"
    first = _snapshot(MONDAY, 1, _event(MONDAY))
    cleared = _snapshot(TUESDAY, 2, _event(TUESDAY, closed=True))
    with closing(open_ledger(path)) as db:
        ledger = DeliveryLedger(db)
        _deliver(ledger, _poll(ledger, first))
        saved, = _poll(ledger, cleared, first)
    with closing(open_ledger(path)) as db:
        ledger = DeliveryLedger(db)
        retried, = _poll(ledger, cleared, first)
        assert retried[0]["id"] == saved[0]["id"]
        _deliver(ledger, [retried])
        assert not _poll(ledger, cleared, first)
        assert ledger.status(saved[0]["id"])["attempts"] == 1

def test_revision_four_day_query_and_transaction_budget(ledger, monkeypatch):
    # Latest, ETF, month end and one tracked ordinary date. Only the latest opens revision alerts.
    month = date(2026, 11, 30)
    cal = {**SSE, TUESDAY: True, WEDNESDAY: True, month: True}
    snaps = {day: _snapshot(day, 1, _event(day, target=day.isoformat())) for day in (MONDAY, TUESDAY, WEDNESDAY)}
    snaps[month] = _snapshot(month, 1)
    ids = {snap.run_id: snap for snap in snaps.values()}
    runs, outputs, sql = [], [], []

    def query(document, variables, deadline):
        if document == source._RUNS:
            day = date.fromisoformat(variables["filter"]["tags"][0]["value"])
            runs.append((day, deadline))
            return {"runsOrError": {"__typename": "Runs", "results": [{"runId": snaps[day].run_id}]}}
        assert document == source._OUTPUT
        outputs.append((variables["id"], deadline))
        report = ids[variables["id"]].report
        return {"logsForRun": {"events": [{
            "stepKey": "generate_data_audit_summary",
            "metadataEntries": [{"label": "data_audit_summary", "jsonString": json.dumps(report)}],
        }]}}

    monkeypatch.setattr(source, "_query", query)
    with ledger.conn:
        ledger.open_issue(MONDAY.isoformat(), ETF, "gap", "tracked")
    ledger.conn.set_trace_callback(sql.append)
    now = datetime(2026, 12, 17, 0, 10, tzinfo=registry.SHANGHAI)
    selections = notifications.prepare_round(
        ledger, now, month, lambda _: cal,
        verify_overdue=lambda *_: pytest.fail("No publication lookup for stock revisions"),
    )
    assert [day for day, _ in runs] == [WEDNESDAY, TUESDAY, month, MONDAY]
    assert [(snaps[d].run_id, deadline) for d, deadline in runs] == outputs
    assert len(selections) == len(ledger.open_revisions()) == 1
    assert selections[0][1][0]["day"] == WEDNESDAY.isoformat()
    assert len(_deliver(ledger, selections)) == 1
    assert sql.count("COMMIT") == 3

def test_revision_retained_stocks_are_not_reported_as_source_matches(ledger, reports, automatic, case):
    decisions = producer.decisions
    decisions.historical(case, automatic)
    assert reports.revise(MONDAY, "2026-12-14", first_planned_date="2026-12-14").success
    target = decisions.NOV20
    path = producer.samples.silver_stock_suspend_daily_path(case["lake"], target)
    path.rename(path.with_suffix(".unavailable"))
    reports.revise(MONDAY, "2026-12-10", hour=13, target_date=target)
    partial = ReportRead("ready", "partial", reports.generate(MONDAY))
    card, = _deliver(ledger, _poll(ledger, partial, verify=_all_published))
    assert "5 只" in _card_text(card, MONDAY)
    decisions.suspension(case, day=target, codes=decisions.HALTED)
    assert reports.revise(TUESDAY, "2026-12-10", target_date=target).success
    done = ReportRead("ready", "complete", reports.generate(TUESDAY))
    batches = _poll(ledger, done, partial, verify=_all_published)
    assert {b["category"]: [m["day"] for m in ms] for b, ms in batches} == {
        "recovery": [target], "alerts": ["2026-12-15"],
    }
    restored, = [c for c in _deliver(ledger, batches) if _title(c) == "已恢复"]
    text = " ".join(_card_text(restored, TUESDAY))
    assert "该日已核定保留 10 只" in text and "一致" not in text

@pytest.mark.parametrize("same_receipt", [True, False])
def test_revision_cross_day_pending_card_only_carries_layers_for_the_same_receipt(ledger, same_receipt):
    original = _event(MONDAY)
    first = _snapshot(MONDAY, 1, original)
    first.report[REVISION]["current"] = [{
        **first.report[REVISION]["totals"], "trade_date": TARGET, "planned_dates": ["2026-12-14"],
        "raw": "changed", "silver": "unchanged",
    }]
    pending, = _poll(ledger, first)
    later = _snapshot(TUESDAY, 2, original if same_receipt else _event(TUESDAY))
    if same_receipt:
        later.report[REVISION]["evidence"]["receipts"] = {}
        later.report[REVISION]["pending"] = [{"trade_date": TARGET, "planned_dates": ["2026-12-14"], "count": 1}]
    resumed, = _poll(ledger, later, first)
    assert resumed[0]["id"] == pending[0]["id"]
    card, = _deliver(ledger, [resumed])
    assert ("Raw 已修正，Silver 未改动" in " ".join(_card_text(card, MONDAY))) is same_receipt


january_reports = producer.january_reports


def test_older_dates_cannot_replace_either_missing_plan_check(ledger, january_reports, automatic, case, monkeypatch):
    reports = january_reports
    monday, tuesday = date(2027, 1, 4), date(2027, 1, 5)
    wednesday, thursday = date(2027, 1, 6), date(2027, 1, 7)
    extra = ["2027-01-05", "2027-01-06", "2026-12-16", "2026-12-17", "2026-11-04", "2026-11-05", "2026-11-06"]
    for trade_day in extra:
        producer.files(case["lake"], trade_day, producer.NEW, producer.NEW)
    automatic[1].add_dynamic_partitions(producer.handoff.ADJ_FACTOR_PARTITION_SET, extra)
    day = date(2026, 12, 11)
    while day <= thursday:
        monkeypatch.setitem(SSE, day, day.weekday() < 5 and day != date(2027, 1, 1))
        day += timedelta(days=1)
    key = "2027-01-04", "adj_factor_revision/plan/not_run"
    missed = ReportRead("ready", "missed", reports.generate(monday))
    alarm, = _poll(ledger, missed, verify=_all_published)
    card, = _deliver(ledger, [alarm])
    assert "应查未运行" in _card_text(card, monday)
    issue = ledger.current_issue(*key)["id"]

    def checked():
        return {r["trade_date"] for r in ledger.plan_progress(issue) if r["receipt"]}

    # Tuesday's regular pair and both historical dates are real receipts, none due Monday.
    assert reports.revise(tuesday, "2027-01-05", tags=producer.scheduled.SCHEDULED).success
    assert automatic[4] == ["2027-01-04", "2026-12-15", "2026-11-02", "2026-11-03"]
    fresh = ReportRead("ready", "tuesday", reports.generate(tuesday))
    assert not _poll(ledger, fresh, missed, verify=_all_published)
    assert not checked() and ledger.current_issue(*key)["id"] == issue

    assert reports.revise(wednesday, "2027-01-06", tags=producer.scheduled.SCHEDULED).success
    assert reports.revise(wednesday, "2027-01-04", hour=11, target_date="2026-12-31").success
    assert automatic[4][4:] == ["2027-01-05", "2026-12-16", "2026-11-04", "2026-11-05", "2026-12-31"]
    partial = ReportRead("ready", "partial", reports.generate(wednesday))
    assert not _poll(ledger, partial, fresh, missed, verify=_all_published)
    assert checked() == {"2026-12-31"} and ledger.current_issue(*key)["id"] == issue

    assert reports.revise(thursday, "2027-01-07", tags=producer.scheduled.SCHEDULED).success
    assert reports.revise(thursday, "2027-01-04", hour=12, target_date="2026-12-14").success
    assert automatic[4][9:] == ["2027-01-06", "2026-12-17", "2026-11-06", "2026-12-14"]
    full = ReportRead("ready", "both", reports.generate(thursday))
    recovery, = _poll(ledger, full, partial, fresh, missed, verify=_all_published)
    assert checked() == {"2026-12-31", "2026-12-14"}
    assert recovery[0]["category"] == "recovery" and recovery[1][0]["issue_id"] == issue
    card, = _deliver(ledger, [recovery])
    text = " ".join(_card_text(card, thursday))
    assert "计划复查日 2027-01-04 · 原计划应查范围已补齐" in text
    assert "2026-12-31" in text and "2026-12-14" in text
    assert "2026-11-02" not in text and "2026-11-03" not in text
    assert not _poll(ledger, full, partial, fresh, missed, verify=_all_published)
