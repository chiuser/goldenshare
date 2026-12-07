"""Archive one completed ETF monitoring day in a single PostgreSQL transaction."""

from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import date, datetime, time
from decimal import Decimal
from hashlib import sha256
import json

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.foundation.models.core.trade_calendar import TradeCalendar
from src.foundation.realtime.market_clock import CN_TIMEZONE
from src.ops.models.ops.etf_minute_monitor_archive import (
    EtfMinuteMonitorDayArchive,
    EtfMinuteMonitorDecisionArchive,
    EtfMinuteMonitorDeliveryArchive,
)

from .baseline import RULES_VERSION
from .runner import _end_time
from .state_store import CompletedMonitorDay, MonitorStateStore


@dataclass(frozen=True, slots=True)
class ArchiveResult:
    status: str
    coverage: str | None = None
    bar_count: int = 0
    decision_count: int = 0
    delivery_count: int = 0
    reason: str | None = None

    def report(self) -> dict:
        result = asdict(self)
        if self.reason is None:
            del result["reason"]
        return result


def _encode(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    raise TypeError(f"不支持的 ETF 归档字段类型：{type(value).__name__}")


def _json(value) -> str:
    return json.dumps(value, default=_encode, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _digest(value) -> str:
    return sha256(_json(value).encode()).hexdigest()


def _archived(status: str, day: EtfMinuteMonitorDayArchive) -> ArchiveResult:
    return ArchiveResult(status, day.coverage, day.bar_count, day.decision_count, day.delivery_count)


def _decision_rows(day: date, decisions: dict[int, dict]) -> list[dict]:
    rows = []
    for minute, item in decisions.items():
        identity = _end_time(day, minute)
        if item["minute"] != minute:
            raise ValueError("收盘判断记录与分钟身份不符")
        checked_at = item.get("late_checked_at")
        rows.append({
            "trade_date": day, "minute_end": identity,
            "deadline_at": datetime.fromisoformat(item["deadline_at"]),
            "decided_at": datetime.fromisoformat(item["decided_at"]),
            "source_state": item["source_state"], "settlement": item["settlement"],
            "late": item["late"], "late_checked_at": datetime.fromisoformat(checked_at) if checked_at else None,
            "evidence": {field: value for field, value in item.items() if field not in {"late", "late_checked_at"}},
        })
    return rows


def _delivery_rows(day: date, target: str, revision: int, deliveries: dict[int, dict]) -> list[dict]:
    rows = []
    for minute, item in deliveries.items():
        if item["message"]["minute"] != minute or item["target"] != target:
            raise ValueError("收盘投递记录与分钟或目标身份不符")
        attempts = [{field: attempt[field] for field in (
            "status", "code", "reason", "started_at", "finished_at", "review_at", "recorded_at",
        ) if field in attempt} for attempt in item["attempts"]]
        stamps = [datetime.fromisoformat(attempt[field]) for attempt in attempts
                  for field in ("started_at", "finished_at", "review_at", "recorded_at") if field in attempt]
        accepted_at = next((datetime.fromisoformat(attempt["finished_at"]) for attempt in reversed(attempts)
                            if attempt["status"] == "accepted"), None)
        rows.append({
            "trade_date": day, "minute_end": _end_time(day, minute), "target_ref": target,
            "status": item["status"], "accepted_at": accepted_at, "updated_at": max(stamps, default=None),
            "monitor_revision": revision, "card_sha256": _digest(item["card"]),
            "evidence": {"attempts": attempts, "message": item["message"], "header": item["card"]["header"],
                         "send_before": item["send_before"]},
        })
    return rows


def _monitor_digest(target: str, monitored: CompletedMonitorDay, decisions: list[dict], deliveries: list[dict]) -> str:
    return _digest((target, monitored.baseline_id, monitored.baseline, monitored.events,
                    [row["evidence"] for row in decisions],
                    [(row["minute_end"], row["target_ref"], row["card_sha256"], row["evidence"]["message"],
                      row["evidence"]["send_before"]) for row in deliveries]))


def _content_digest(frozen: str, monitored: CompletedMonitorDay, decisions: list[dict], deliveries: list[dict]) -> str:
    return _digest((frozen, monitored.sent, monitored.revision, deliveries,
                    [(row["late"], row["late_checked_at"]) for row in decisions]))


def _lock_day(session: Session, day: date) -> None:
    session.execute(select(func.pg_advisory_xact_lock(func.hashtext("ops.etf_minute_monitor_day_archive"),
                                                      day.toordinal())))


def archive_trade_date(
    day: date, *, session_factory: Callable[[], Session], monitor: MonitorStateStore, now: datetime,
) -> ArchiveResult:
    if monitor.day != day or monitor.target != "live":
        raise ValueError("只可归档同一交易日的正式监控")
    local_now = now.astimezone(CN_TIMEZONE)
    with session_factory() as session:
        is_open = session.scalar(select(TradeCalendar.is_open).where(
            TradeCalendar.exchange == "SSE", TradeCalendar.trade_date == day,
        ))
    if is_open is None:
        raise ValueError("ETF 收盘归档缺少该日 SSE 交易日历")
    if not is_open:
        return ArchiveResult("market_closed")
    if local_now < datetime.combine(day, time(15), CN_TIMEZONE):
        return ArchiveResult("waiting", reason="before_market_close")

    expired = monitor.has_expired(local_now)
    monitored = None if expired else monitor.read_completed_day()
    if monitored is None and not expired:
        return ArchiveResult("waiting", reason="monitor_not_finalized")

    with session_factory() as session, session.begin():
        _lock_day(session, day)
        current = session.get(EtfMinuteMonitorDayArchive, day)
        if current is not None and current.source_mode != monitor.target:
            raise ValueError("同日归档来源模式与已提交记录不符")
        if monitored is None:
            if current is None:
                return ArchiveResult("source_missing", reason="redis_retention_expired")
            return _archived("unchanged", current)

        if any(item["baseline_id"] != monitored.baseline_id for item in monitored.decisions.values()):
            raise ValueError("收盘判断记录引用了不同的基准")
        if current is not None and current.monitor_revision > monitored.revision:
            return _archived("stale", current)
        decisions = _decision_rows(day, monitored.decisions)
        deliveries = _delivery_rows(day, monitor.target, monitored.revision, monitored.deliveries)
        monitor_digest = _monitor_digest(monitor.target, monitored, decisions, deliveries)
        if current is None:
            evidence = {
                "version": 2, "rules_version": RULES_VERSION, "codes": list(monitor.spec.codes),
                "baseline": monitored.baseline, "events": monitored.events, "monitor_digest": monitor_digest,
            }
            expected_codes = set(monitor.spec.codes)
            complete = all(
                item["settlement"] == "complete" and set(item["used_codes"]) == expected_codes
                for item in monitored.decisions.values()
            )
            frozen = _digest(evidence)
            current = EtfMinuteMonitorDayArchive(
                trade_date=day, source_mode=monitor.target, coverage="complete" if complete else "partial",
                baseline_id=monitored.baseline_id, monitor_revision=monitored.revision,
                immutable_digest=frozen, digest=_content_digest(frozen, monitored, decisions, deliveries),
                bar_count=0, decision_count=len(decisions), delivery_count=len(deliveries),
                evidence=evidence | {"sent": monitored.sent}, archived_at=now, updated_at=now,
            )
            session.add(current)
            session.flush()
            session.add_all(EtfMinuteMonitorDecisionArchive(**row) for row in decisions)
            session.add_all(EtfMinuteMonitorDeliveryArchive(**row) for row in deliveries)
            status = "written"
        else:
            # Existing archives keep their original coverage, digest and storage version.
            if current.evidence["monitor_digest"] != monitor_digest:
                raise ValueError("同日归档不可修改已冻结的判断或卡片")
            digest = _content_digest(current.immutable_digest, monitored, decisions, deliveries)
            if current.digest == digest:
                _verify_identities(session, day, decisions, deliveries)
                return _archived("unchanged", current)
            _update_evidence(session, day, decisions, deliveries, monitored.revision > current.monitor_revision)
            current.digest = digest
            current.evidence = current.evidence | {"sent": monitored.sent}
            current.monitor_revision, current.updated_at = monitored.revision, now
            status = "updated"
        session.flush()
        _verify_identities(session, day, decisions, deliveries)
        return _archived(status, current)


def _update_evidence(session: Session, day: date, decisions: list[dict], deliveries: list[dict],
                     newer_delivery_revision: bool) -> None:
    stored_decisions = {row.minute_end: row for row in session.scalars(select(EtfMinuteMonitorDecisionArchive).where(
        EtfMinuteMonitorDecisionArchive.trade_date == day,
    ))}
    for row in decisions:
        found = stored_decisions[row["minute_end"]]
        if (any(row["late"].get(code) != stamp for code, stamp in found.late.items())
                or (found.late_checked_at is not None and found.late_checked_at != row["late_checked_at"])):
            raise ValueError("同日归档迟到行情证据不能回退")
        found.late, found.late_checked_at = row["late"], row["late_checked_at"]

    stored_deliveries = {(row.minute_end, row.target_ref): row for row in session.scalars(
        select(EtfMinuteMonitorDeliveryArchive).where(EtfMinuteMonitorDeliveryArchive.trade_date == day),
    )}
    for row in deliveries:
        found = stored_deliveries[row["minute_end"], row["target_ref"]]
        fields = ("status", "accepted_at", "updated_at", "evidence")
        if all(getattr(found, name) == row[name] for name in fields):
            continue
        if not newer_delivery_revision or found.status == "accepted" or (
            found.updated_at is not None and (row["updated_at"] is None or found.updated_at > row["updated_at"])
        ):
            raise ValueError("同日归档投递证据不能回退")
        for name in (*fields, "monitor_revision"):
            setattr(found, name, row[name])


def _verify_identities(session: Session, day: date, decisions: list[dict],
                       deliveries: list[dict]) -> None:
    for model, rows, fields in (
        (EtfMinuteMonitorDecisionArchive, decisions, ("minute_end",)),
        (EtfMinuteMonitorDeliveryArchive, deliveries, ("minute_end", "target_ref")),
    ):
        keys = set(session.execute(select(*(getattr(model, name) for name in fields)).where(model.trade_date == day)))
        if keys != {tuple(row[name] for name in fields) for row in rows}:
            raise ValueError(f"ETF 收盘归档主键对账失败：{model.__tablename__}")
