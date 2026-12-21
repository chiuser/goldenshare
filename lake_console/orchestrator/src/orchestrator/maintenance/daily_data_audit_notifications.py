"""Single-round DG audit notification entry point. It neither launches nor alters DG jobs."""

import argparse
import fcntl
import json
import logging
import os
import sqlite3
import sys
from collections import defaultdict, deque
from contextlib import closing
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from pathlib import Path
from time import monotonic, sleep

import duckdb

from orchestrator.defs.daily_data_audit.alert_candidates import (
    select_daily_audit_alerts,
)
from orchestrator.defs.daily_data_audit.board_summary import mapping_resolved
from orchestrator.defs.daily_data_audit.registry import (
    DC_CONCEPT_CLASSIFICATION,
    ETF_SHARE_SIZE,
    SHANGHAI,
    audit_refresh_dates,
    index_weight_audit_deadline,
    read_calendar,
    targets_for_day,
)
from orchestrator.defs.duckdb_connection import DEFAULT_DUCKDB_CONNECTION_SETTINGS
from orchestrator.defs.index_weight_contract import INDEX_WEIGHT_ASSET
from orchestrator.defs.notifications.feishu import (
    WEBHOOK_BODY_LIMIT,
    send_signed_card,
    signed_card_body,
    validate_card_webhook,
)
from orchestrator.defs.paths import DEFAULT_LAKE_ROOT
from orchestrator.maintenance.audit_notification_cards import (
    CARD_ELEMENT_LIMIT,
    REPORT_ASSET,
    TITLES,
    CardNotice,
    asset_notice,
    build_card,
    card_element_count,
    card_time,
)
from orchestrator.maintenance.audit_notification_ledger import (
    DeliveryLedger,
    delivery_category,
    open_ledger,
)
from orchestrator.maintenance.audit_notification_revision import (
    MISSED,
    PREFIX,
    RevisionRound,
    preview_revisions,
)
from orchestrator.maintenance.audit_notification_source import (
    outdated_report,
    read_overdue_publications,
    read_report,
    read_revision,
    validate_report,
    verify_mapping,
)

STATE_DIR = Path.home() / ".goldenshare" / "data_audit_notifications"
CHECK_AT = time(0, 10)
_PRIORITY = {"overdue": 0, "gap": 1, "manual_review": 2}
_LOG = logging.getLogger(__name__)


def _scopes(ledger: DeliveryLedger, today: date, start: date, calendar: dict) -> dict:
    if today - timedelta(days=1) not in calendar:
        _LOG.warning("交易日历缺少 %s，无法确定本轮业务日期", today - timedelta(days=1))
        return {}
    previous, etf_day, month_end = audit_refresh_dates(today, calendar)
    scopes = {}
    if previous is not None and previous >= start:
        scopes[previous] = None
    if etf_day is not None and etf_day >= start and etf_day != previous:
        scopes[etf_day] = {ETF_SHARE_SIZE}
    if month_end is not None and month_end >= start:
        review = ledger.review(month_end.isoformat())
        if month_end != previous and (review is None or not review["month_complete"]):
            scopes.setdefault(month_end, set()).add(INDEX_WEIGHT_ASSET)
    old = ledger.next_old_day(start, today, set(scopes))
    if old is not None:
        scopes[old] = set()
    return scopes


def _asset_findings(report: dict, calendar: dict, selected: set[str] | None, tracked: set[str]) -> dict:
    day = date.fromisoformat(report["business_date"])
    targets = {item.asset_key: item for item in targets_for_day(day, calendar)}
    alerts = select_daily_audit_alerts(report, calendar)
    findings = {}
    for key in tracked:
        target = targets.get(key)
        if target is None or (target.excluded_reason and (
            target.excluded_reason != "仅考核更新" or target.requires_update is False
        )):
            findings[key] = ("withdrawn", None)
    for row in report["rows"]:
        key = row["scope"]["asset_key"]
        if key in findings or (selected is not None and key not in selected and key not in tracked):
            continue
        if mapping_resolved(row):
            findings[key] = ("withdrawn", None)
            continue
        if kind := alerts.get(key):
            findings[key] = (kind, asset_notice(row, kind))
            continue
        target = targets.get(key)
        if target is None:
            continue
        status = row["update"]["status"]
        if status == "not_required" and target.excluded_reason:
            findings[key] = ("withdrawn", None)
        elif (
            status == "updated" and target.excluded_reason == "仅考核更新"
            or row["completeness"]["status"] == "complete" and (
                status == "updated" or status == "not_required" and target.requires_update is False
            )
        ):
            findings[key] = ("recovered", asset_notice(row, "recovered", report_time=report["generated_at"]))
    return findings


def _report_finding(ledger, day, snapshot, now, review, scoped):
    if snapshot.state == "ready":
        return "recovered", CardNotice("当日日报可读取", fields={
            "生成时间": card_time(snapshot.report["generated_at"]), "当前状态": "可读取",
        })
    if scoped or review["run_id"] or now < datetime.combine(
        date.fromisoformat(day) + timedelta(days=1), CHECK_AT, SHANGHAI
    ):
        return None
    if snapshot.state == "unavailable":
        current = ledger.current_issue(day, REPORT_ASSET)
        if current and current["kind"] == "not_generated":
            return None
    fields = {"核查时间": card_time(now.isoformat())}
    if last := ledger.last_generated():
        fields["上次成功"] = card_time(last)
    subject = "尚未找到当日日报" if snapshot.state == "not_generated" else "暂时读不到当日日报"
    return snapshot.state, CardNotice(subject, snapshot.diagnosis, fields)


def _withdraw_obsolete(ledger, day, findings, timestamp):
    """Release old reservations before recording a change of notice kind."""
    for batch in ledger.batches(day):
        for member in ledger.members(batch["id"]):
            result = findings.get(member["asset"])
            if result is not None and result[0] != member["kind"]:
                ledger.withdraw_member(batch["id"], member["issue_id"])
        ledger.cancel_empty(batch["id"], timestamp)


def _record_findings(ledger, day, findings, run_id, timestamp, revision_members):
    groups = defaultdict(list)
    for key, (kind, message) in sorted(
        findings.items(), key=lambda item: (_PRIORITY.get(item[1][0], 3), item[0])
    ):
        if kind in {"recovered", "withdrawn"}:
            current = ledger.current_issue(day, key)
            if not current:
                continue
            issue_id = current["id"]
            ledger.end_issue(issue_id, kind, run_id)
            original = ledger.last_accepted_kind(issue_id)
            if kind == "recovered" and original:
                if key == REPORT_ASSET:
                    label = "日报已生成" if original == "not_generated" else "日报已可核实"
                    message = replace(message, subject=label)
                message = replace(message, fields={**message.fields, "原提醒": TITLES[original][0]})
                groups[delivery_category(key, kind)].append((issue_id, kind, message.encode()))
            continue
        issue_id = ledger.open_issue(day, key, kind, run_id)
        if not ledger.has_notice(issue_id, kind):
            groups[delivery_category(key, kind)].append((issue_id, kind, message.encode()))
    for member in revision_members:
        groups[delivery_category(PREFIX, member[1])].append(member)
    return [ledger.queue(day, members, category, timestamp, run_id) for category, members in groups.items()]


def _delivery_members(ledger, day, findings, run_id, revisions, calendar, now, verify_overdue, review_log):
    pending = [(batch, ledger.members(batch["id"])) for batch in ledger.batches(day.isoformat())]
    review_log["candidates"] = sum(len(members) for _, members in pending)
    review_log["held"] = defaultdict(int)
    overdue = {
        m["asset"] for _, members in pending for m in members
        if m["kind"] == "overdue" and m["asset"] in findings
    }
    publications = verify_overdue(day, calendar, now, overdue) if overdue else {}
    if "unverified" in publications.values():
        _LOG.warning("日报 %s 部分待发超期事项暂无法复核交付，仅保留这些事项待核", day)

    selected = set()
    for batch, members in pending:
        ready, held = [], []
        for member in members:
            asset = member["asset"]
            publication = publications.get(asset, "unverified") if member["kind"] == "overdue" else None
            if asset.startswith(PREFIX):
                verified = revisions.member(member)
                if not verified:
                    review_log["held"]["revision"] += 1
                    held.append(member)
                    continue
                member["text"], member["summary_run_id"] = verified
            elif asset not in findings or publication == "unverified":
                review_log["held"]["publication" if asset in findings else "report"] += 1
                held.append(member)
                continue
            elif publication == "published":
                review_log["published"] = review_log.get("published", 0) + 1
                ledger.withdraw_member(batch["id"], member["issue_id"])
                continue
            elif member["kind"] != "recovered":
                # Recovery keeps the report that closed the issue.
                member["text"] = findings[asset][1].encode()
                member["summary_run_id"] = run_id
            ready.append(member)

        if not ready and not held:
            ledger.cancel_empty(batch["id"], now.isoformat())
        if not ready or batch["category"] in selected:
            continue
        selected.add(batch["category"])
        if held:
            review_log["reserved"].append(ledger.split_pending(batch, held, now.isoformat()))
        for member in ready:
            if member["kind"] != "recovered":
                ledger.update_member(batch["id"], member["issue_id"], member["text"], member["summary_run_id"])
        yield batch, ready


def reconcile_revision(ledger, now, start, day, load_calendar, fetch_report=read_report):
    """Read just two full reports while holding the same poll lock as --once."""
    today = now.astimezone(SHANGHAI).date()
    result = {"requested_day": day.isoformat(), "status": "skipped", "issues": []}
    if day < start:
        return {**result, "reason": "指定日期早于提醒起始日"}
    issues = ledger.open_revisions()
    if not issues:
        return {**result, "reason": "没有已跟踪且仍未解决的股票复权因子事项"}
    result["issues"] = [{"issue_id": i["id"], "date": i["day"], "asset": i["asset"]} for i in issues]
    try:
        calendar = load_calendar(today)
        latest = audit_refresh_dates(today, calendar)[0]
        if not latest or calendar.get(today - timedelta(days=1)) is None:
            return {**result, "reason": "无法确定最近已结束开市日"}
        result["latest_day"] = latest.isoformat()
        if day >= latest:
            return {**result, "reason": "指定日期须早于最近日报日，最近日报由常规核查处理"}
        if day not in calendar or ledger.needs_plan_scope(day.isoformat(), MISSED):
            calendar = {**calendar, **load_calendar(day)}
    except (OSError, duckdb.Error):
        return {**result, "reason": "交易日历暂无法读取"}
    if calendar.get(day) is not True:
        return {**result, "reason": "指定日期休市" if calendar.get(day) is False else "指定日期缺少交易日历"}

    snapshots = []
    for requested in (latest, day):
        snapshot = fetch_report(requested, None)
        if snapshot.state != "ready" or not read_revision(snapshot.report):
            return {**result, "reason": f"{requested} 日报或股票复权因子复查依据不可用"}
        prior = ledger.review(requested.isoformat())
        if prior and outdated_report(snapshot, prior["generated_at"], prior["run_id"]):
            return {**result, "reason": f"{requested} 日报版本落后或与已读版本冲突"}
        snapshots.append(snapshot)
    with ledger.conn:
        revisions = RevisionRound(ledger, now.isoformat())
        results = revisions.reconcile_known(issues, *snapshots, calendar)
    if all(item["status"] == "recovered" for item in results):
        status = "reconciled"
    elif any(item["status"] == "recovered" or item.get("completed") for item in results):
        status = "partial"
    else:
        status = "pending"
    return {**result, "status": status, "issues": results}


def prepare_round(ledger, now, start, load_calendar, fetch_report=read_report, *, verify_overdue, activity=None):
    """Commit the plan before releasing any batch to the network."""
    now = now.astimezone(SHANGHAI)
    timestamp = now.isoformat()
    if activity is None:
        activity = {}
    activity.update(start_date=start.isoformat(), reviews=[])
    try:
        calendar = load_calendar(now.date())
    except (OSError, duckdb.Error) as exc:
        _LOG.warning("交易日历暂无法读取（%s）", type(exc).__name__)
        calendar = None
    selections = []
    with ledger.conn:
        ledger.recover_interrupted(timestamp)
        if calendar is None or calendar.get(now.date() - timedelta(days=1)) is None:
            activity["status"] = "calendar_unknown"
            return selections
        scopes = _scopes(ledger, now.date(), start, calendar)
        if not scopes:
            previous = audit_refresh_dates(now.date(), calendar)[0]
            activity["status"] = "before_start" if previous and previous < start else "no_business_day"
        revisions = RevisionRound(ledger, timestamp)
        for day, selected in scopes.items():
            label = day.isoformat()
            record = {"day": label, "state": "calendar_unknown"}
            activity["reviews"].append(record)
            ledger.checked(label, timestamp)
            try:
                day_calendar = calendar if day in calendar else load_calendar(day)
            except (OSError, duckdb.Error) as exc:
                _LOG.warning("%s 交易日历暂无法读取（%s）", label, type(exc).__name__)
                continue
            if day_calendar.get(day) is not True:
                if day_calendar.get(day) is False:
                    record["state"] = "closed"
                continue
            review = ledger.review(label)
            needs_revision = selected is None and (ledger.pending_revisions() or ledger.needs_plan_scope(label, MISSED))
            known = None if needs_revision or ledger.batches(label) else review["run_id"]
            snapshot = fetch_report(day, known)
            record.update(state=snapshot.state, run_id=snapshot.run_id)
            if snapshot.state == "unchanged":
                record["generated_at"] = review["generated_at"]
                continue
            if snapshot.state == "unavailable":
                _LOG.warning("日报 %s 暂无法核实", label)
            findings = {}
            hold_mapping = False
            revision_members = []
            if snapshot.state == "ready":
                generated = snapshot.report["generated_at"]
                record["generated_at"] = generated
                if outdated_report(snapshot, review["generated_at"], review["run_id"]):
                    record["state"] = "version_conflict"
                    continue
                findings = _asset_findings(snapshot.report, day_calendar, selected, ledger.tracked_assets(label))
                key = DC_CONCEPT_CLASSIFICATION
                if key in findings and findings[key][0] == "manual_review":
                    original = next(r for r in snapshot.report["rows"] if r["scope"]["asset_key"] == key)
                    current = verify_mapping(original, now)
                    if current is None:
                        hold_mapping = True
                        _LOG.warning("%s 无法复核板块映射的后续发布，暂缓该项提醒", label)
                    elif mapping_resolved(current):
                        findings[key] = ("withdrawn", None)
                    else:
                        findings[key] = ("manual_review", asset_notice(current, "manual_review"))
                if selected is None:
                    revision_members = revisions.reconcile(snapshot, day_calendar)
                ledger.save_report(label, snapshot.run_id, generated)
                if day == audit_refresh_dates(now.date(), day_calendar)[2]:
                    for row in snapshot.report["rows"]:
                        if row["scope"]["asset_key"] == INDEX_WEIGHT_ASSET and (
                            datetime.fromisoformat(row["observed_at"]) >= index_weight_audit_deadline(day)
                            and not any(c["reason"]["code"] == "delivery_in_progress"
                                        for c in row["completeness"]["components"])
                        ):
                            ledger.finish_month(label)
            diagnostic = _report_finding(
                ledger, label, snapshot, now, review,
                selected is not None and REPORT_ASSET not in ledger.tracked_assets(label),
            )
            if diagnostic:
                findings[REPORT_ASSET] = diagnostic
            _withdraw_obsolete(ledger, label, findings, timestamp)
            record["reserved"] = _record_findings(ledger, label, findings, snapshot.run_id, timestamp, revision_members)
            if hold_mapping:
                # Keep its reservation so an unchanged report is checked on the next round.
                del findings[DC_CONCEPT_CLASSIFICATION]
            selections.extend(_delivery_members(
                ledger, day, findings, snapshot.run_id, revisions, day_calendar, now, verify_overdue, record,
            ))
            if snapshot.state == "ready" and not record["candidates"]:
                record["state"] = "no_new_notices"
            elif snapshot.state != "ready":
                record["report_alert"] = diagnostic is not None
    return selections


def _body(secret, batch, members, timestamp, *, metrics=None):
    # Try the complete card first: it has no omission line. Among shortened
    # cards, each additional summary row increases both size and element count.
    low, high = 0, min(len(members), CARD_ELEMENT_LIMIT)
    shown = high
    best = None
    while low <= high:
        card = build_card(batch["day"], batch["category"], batch["id"], members, shown=shown)
        elements = card_element_count(card)
        if elements <= CARD_ELEMENT_LIMIT and len(body := signed_card_body(card, timestamp, secret)) <= WEBHOOK_BODY_LIMIT:
            best = body, elements
            low = shown + 1
        else:
            high = shown - 1
        shown = (low + high) // 2
    if best is None:
        raise ValueError("Even the audit card heading exceeds the card limits")
    body, elements = best
    if metrics is not None:
        metrics.update(body_bytes=len(body), elements=elements)
    return body


def deliver_round(ledger, selections, webhook, secret, *, send=send_signed_card, activity=None):
    timestamps = deque()
    for batch, members in selections:
        now = monotonic()
        while timestamps and now - timestamps[0] >= 60:
            timestamps.popleft()
        delay = max(
            0,
            timestamps[-5] + 1 - now if len(timestamps) >= 5 else 0,
            timestamps[-100] + 60 - now if len(timestamps) >= 100 else 0,
        )
        if delay:
            sleep(delay)
        started = datetime.now(SHANGHAI)
        sent = {"batch": batch["id"], "day": batch["day"], "members": len(members), "status": "sending"}
        body = _body(secret, batch, members, int(started.timestamp()), metrics=sent)
        with ledger.conn:
            ledger.sending(batch["id"], started.isoformat())
        if activity is not None:
            activity.setdefault("deliveries", []).append(sent)
        timestamps.append(monotonic())
        receipt = send(webhook, body)
        with ledger.conn:
            status = ledger.finish(batch["id"], receipt, datetime.now(SHANGHAI).isoformat())
        sent.update(status=status, code=receipt.code)
        if receipt.sub_code is not None:
            sent["sub_code"] = receipt.sub_code


def _preview(path: Path, load_calendar) -> list[dict]:
    report = json.loads(path.read_text())
    day = date.fromisoformat(report["business_date"])
    validate_report(report, day)
    calendar = load_calendar(day)
    findings = _asset_findings(report, calendar, None, set()) if calendar.get(day) else {}
    members = [
        {"kind": kind, "text": notice.encode()}
        for _, (kind, notice) in sorted(
            findings.items(), key=lambda item: (_PRIORITY.get(item[1][0], 3), item[0])
        ) if kind in _PRIORITY
    ]
    if calendar.get(day):
        members.extend(preview_revisions(report, calendar))
    if not members:
        return []
    batch = {"day": day.isoformat(), "category": "alerts", "id": "preview"}
    return [json.loads(_body("preview", batch, members, int(datetime.now(SHANGHAI).timestamp())))["card"]]


def _report_day(value: str) -> date:
    day = date.fromisoformat(value)
    if value != day.isoformat():
        raise argparse.ArgumentTypeError("请按 YYYY-MM-DD 指定日报业务日")
    return day


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--once", action="store_true")
    modes.add_argument("--preview", type=Path, metavar="REPORT_JSON")
    modes.add_argument("--status", metavar="BATCH_ID")
    modes.add_argument("--reconcile-revision", type=_report_day, metavar="YYYY-MM-DD",
                       help="按已知处理日核实已跟踪的股票复权因子事项，本次不发送飞书")
    args = parser.parse_args()
    if args.once:
        started = datetime.now(SHANGHAI)
        activity = {"started_at": started.isoformat(), "status": "started", "deliveries": []}
        print(json.dumps(activity), file=sys.stderr, flush=True)
    try:
        if args.status:
            with closing(open_ledger(STATE_DIR / "delivery.sqlite3", read_only=True)) as conn:
                status = DeliveryLedger(conn).status(args.status)
            print(json.dumps(status, ensure_ascii=False))
            return 0 if status else 1
        settings = replace(DEFAULT_DUCKDB_CONNECTION_SETTINGS, temp_directory=STATE_DIR)

        def load_calendar(day):
            return read_calendar(Path(DEFAULT_LAKE_ROOT), day, read_settings=settings)

        if args.preview:
            print(json.dumps(_preview(args.preview, load_calendar), ensure_ascii=False))
            return 0
        path = STATE_DIR / "delivery.sqlite3"
        directed = args.reconcile_revision
        try:
            start = date.fromisoformat(os.environ["GOLDENSHARE_DATA_AUDIT_NOTIFY_START_DATE"])
        except (KeyError, ValueError):
            if not directed:
                raise
            print(json.dumps({"status": "skipped", "requested_day": directed.isoformat(),
                              "reason": "提醒起始日缺失或格式错误"}, ensure_ascii=False))
            return 1
        if directed:
            if not path.is_file():
                print(json.dumps({"status": "skipped", "requested_day": directed.isoformat(),
                                  "reason": "通知账本不存在"}, ensure_ascii=False))
                return 1
        else:
            webhook = os.environ["GOLDENSHARE_DATA_AUDIT_FEISHU_WEBHOOK_URL"]
            secret = os.environ["GOLDENSHARE_DATA_AUDIT_FEISHU_WEBHOOK_SECRET"]
            validate_card_webhook(webhook)
            if not secret.strip():
                raise ValueError("Missing Feishu audit signing secret")
        with (STATE_DIR / "poll.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                if directed:
                    print(json.dumps({"status": "skipped", "requested_day": directed.isoformat(),
                                      "reason": "通知账本正在使用"}, ensure_ascii=False))
                    return 1
                activity["status"] = "locked"
                return 0
            with closing(open_ledger(path)) as conn:
                ledger = DeliveryLedger(conn)
                if directed:
                    result = reconcile_revision(ledger, datetime.now(SHANGHAI), start, directed, load_calendar)
                    print(json.dumps(result, ensure_ascii=False))
                    return 0 if result["status"] == "reconciled" else 1
                selected = prepare_round(
                    ledger, started, start, load_calendar, verify_overdue=read_overdue_publications, activity=activity,
                )
                activity["planned"] = [batch["id"] for batch, _ in selected]
                deliver_round(ledger, selected, webhook, secret, activity=activity)
                if activity["status"] == "started":
                    activity["status"] = "complete" if all(
                        item["status"] == "accepted" for item in activity["deliveries"]
                    ) else "delivery_failed"
            print(json.dumps({"processed_batches": len(selected)}))
            return 0
    except (OSError, KeyError, ValueError, TypeError, duckdb.Error, sqlite3.Error) as exc:
        # Exceptions from transport or configuration may carry a target URL.
        if args.once:
            activity.update(status="failed", error=type(exc).__name__)
        print(f"数据审计提醒本轮未完成（{type(exc).__name__}）。")
        return 1
    finally:
        if args.once:
            if activity["status"] == "started":
                activity["status"] = "interrupted"
            activity["finished_at"] = datetime.now(SHANGHAI).isoformat()
            print(json.dumps(activity, ensure_ascii=False), file=sys.stderr, flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
