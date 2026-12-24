"""Append-only locally confirmed facts and the DG fund status lookup."""

from __future__ import annotations

import os
import re
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import date, datetime, time, timedelta
from enum import StrEnum
from pathlib import Path
from urllib.parse import urlsplit
from uuid import NAMESPACE_URL, uuid4, uuid5
from zoneinfo import ZoneInfo

import psycopg2
from psycopg2.extensions import connection
from psycopg2.extras import Json, RealDictCursor

from orchestrator.defs.fund_daily_minute_evidence import (
    MINUTE_SOURCES,
    OPERATOR_REASON,
    OPERATOR_SOURCE,
    valid_minute_receipt,
)

SHANGHAI = ZoneInfo("Asia/Shanghai")
READ_URL = "LAKE_META_POSTGRES_URL"
WRITE_URL = "LAKE_META_POSTGRES_WRITE_URL"
CONFIRMED_FACTS_READ_FAILED = "confirmed_business_facts_read_failed"


class FactType(StrEnum):
    FUND_LIQUIDATION_STARTED = "fund_liquidation_started"
    FUND_DELISTED = "fund_delisted"
    FUND_FULL_DAY_SUSPENSION = "fund_full_day_suspension"
    FUND_DAILY_EXCHANGE_TRADE = "fund_daily_exchange_trade"
    FUND_DAILY_MINUTE_ZERO = "fund_daily_minute_zero"


TRADE_FACT_TYPES = (FactType.FUND_DAILY_EXCHANGE_TRADE, FactType.FUND_DAILY_MINUTE_ZERO)
ANNOUNCEMENT_FACT_TYPES = tuple(kind for kind in FactType if kind not in TRADE_FACT_TYPES)
LISTED_FUND = "listed_fund"


class ConfirmedFactsError(ValueError):
    """An invalid input, unavailable registry, or conflicting fact."""


@dataclass(frozen=True)
class Evidence:
    publisher: str
    url: str
    announcement_id: str | None = None

    def __post_init__(self) -> None:
        url = urlsplit(self.url)
        if (
            not self.publisher.strip()
            or url.scheme not in {"http", "https"}
            or not url.netloc
        ):
            raise ConfirmedFactsError("公告证据须填写发布机构与有效的公告链接。")


@dataclass(frozen=True)
class FactDetails:
    effective_from: date
    effective_until: date | None
    evidence: tuple[Evidence, ...]
    reason: str

    def __post_init__(self) -> None:
        if (
            self.effective_until is not None
            and self.effective_until <= self.effective_from
        ):
            raise ConfirmedFactsError("结束日期必须晚于生效日期。")
        if not self.evidence or not self.reason.strip():
            raise ConfirmedFactsError("登记和更正须填写公告证据及说明。")


@dataclass(frozen=True)
class FactRevision:
    fact_id: str
    revision: int
    action: str
    subject_type: str
    subject_key: str
    fact_type: FactType
    time_precision: str
    effective_from: datetime
    effective_until: datetime | None
    evidence: tuple[Evidence | dict, ...]
    reason: str
    recorded_by: str
    recorded_at: datetime

    def applies_on(self, day: date) -> bool:
        start = datetime.combine(day, time.min, tzinfo=SHANGHAI)
        end = start + timedelta(days=1)
        return self.effective_from < end and (
            self.effective_until is None or self.effective_until > start
        )


@dataclass(frozen=True)
class FundStatus:
    subject_key: str
    business_date: date
    source_status: str | None
    status: str
    fact: FactRevision | None


_TABLE = "public.confirmed_business_facts"
_COLUMNS = """fact_id::text AS fact_id, revision, action, subject_type, subject_key,
    fact_type, time_precision, effective_from, effective_until, evidence, reason,
    recorded_by, recorded_at"""


def validate_etf_code(subject_key: str) -> str:
    if not re.fullmatch(r"[0-9]{6}\.(SH|SZ)", subject_key):
        raise ConfirmedFactsError("ETF 代码须为六位数字加 .SH 或 .SZ。")
    return subject_key


def _start_of_day(day: date | None) -> datetime | None:
    return None if day is None else datetime.combine(day, time.min, tzinfo=SHANGHAI)


def _revision(row: dict) -> FactRevision:
    fact_type = FactType(row["fact_type"])
    return FactRevision(
        **{
            **row,
            "fact_type": fact_type,
            "evidence": (
                tuple(row["evidence"])
                if fact_type in TRADE_FACT_TYPES
                else tuple(Evidence(**entry) for entry in row["evidence"])
            ),
        }
    )


@contextmanager
def connect_confirmed_facts(*, writable: bool = False) -> Iterator[connection]:
    """Open a bounded, local transaction using the configured role for this operation."""
    env_name = WRITE_URL if writable else READ_URL
    dsn = os.environ.get(env_name)
    if not dsn:
        raise ConfirmedFactsError(f"请配置 {env_name}。")
    with _local_transaction(dsn, writable=writable, env_name=env_name) as db:
        yield db


@contextmanager
def _local_transaction(dsn: str, *, writable: bool, env_name: str) -> Iterator[connection]:
    try:
        settings = psycopg2.extensions.parse_dsn(dsn)
    except psycopg2.Error:
        raise ConfirmedFactsError(f"{env_name} 的连接配置无效。") from None
    host = settings.get("host", "")
    local_socket = Path(host).is_absolute() and "," not in host
    if (
        settings.get("dbname") != "goldenshare_lake_meta"
        or (settings.get("service") or os.environ.get("PGSERVICE"))
        or (not local_socket and host not in {"localhost", "127.0.0.1", "::1"})
        or (settings.get("hostaddr") or os.environ.get("PGHOSTADDR", ""))
        not in {"", "127.0.0.1", "::1"}
    ):
        raise ConfirmedFactsError(f"{env_name} 须指向本机 goldenshare_lake_meta。")
    try:
        db = psycopg2.connect(dsn, connect_timeout=10)
    except psycopg2.OperationalError:
        raise ConfirmedFactsError("连接本机业务事实登记库失败。") from None
    try:
        db.set_session(
            readonly=not writable,
            isolation_level="SERIALIZABLE" if writable else "READ COMMITTED",
        )
        with db:
            yield db
    except (psycopg2.errors.SerializationFailure, psycopg2.errors.UniqueViolation):
        raise ConfirmedFactsError("当前登记已变化，请查看最新记录再提交。") from None
    finally:
        db.close()


def _effective_facts(
    cursor,
    *,
    subject_type: str,
    fact_types: Sequence[FactType],
    start: datetime,
    end: datetime | None,
    subject_keys: Sequence[str] | None,
) -> list[FactRevision]:
    cursor.execute(
        f"""
        WITH latest AS (
            SELECT DISTINCT ON (facts.fact_id) {_COLUMNS}
            FROM {_TABLE} AS facts
            WHERE subject_type = %s
              AND (%s::text[] IS NULL OR subject_key = ANY(%s::text[]))
            ORDER BY facts.fact_id, revision DESC
        )
        SELECT * FROM latest
        WHERE fact_type = ANY(%s) AND action <> 'revoke'
          AND (%s::timestamptz IS NULL OR effective_from < %s)
          AND (effective_until IS NULL OR effective_until > %s)
        ORDER BY subject_key, fact_type, fact_id
        """,
        (subject_type, subject_keys, subject_keys, list(fact_types), end, end, start),
    )
    return [_revision(row) for row in cursor.fetchall()]


def find_effective_facts(
    db: connection,
    *,
    subject_type: str,
    fact_types: Sequence[FactType],
    window_start: date,
    window_end_exclusive: date,
    subject_keys: Sequence[str] | None = None,
) -> list[FactRevision]:
    """Get current facts overlapping the given Shanghai date window."""
    if window_end_exclusive <= window_start:
        raise ConfirmedFactsError("查询结束日期必须晚于开始日期。")
    codes = None if subject_keys is None else list(subject_keys)
    with db.cursor(cursor_factory=RealDictCursor) as cursor:
        return _effective_facts(
            cursor,
            subject_type=subject_type,
            fact_types=fact_types,
            start=_start_of_day(window_start),
            end=_start_of_day(window_end_exclusive),
            subject_keys=codes,
        )


def list_fact_history(
    db: connection,
    *,
    fact_id: str | None = None,
    subject_key: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[FactRevision]:
    if (fact_id is None) == (subject_key is None):
        raise ConfirmedFactsError("请指定一个事实编号或 ETF 代码。")
    if limit <= 0 or offset < 0:
        raise ConfirmedFactsError("每页记录数须为正数，起始偏移量须为非负数。")
    with db.cursor(cursor_factory=RealDictCursor) as cursor:
        if fact_id is not None:
            cursor.execute(
                f"""SELECT {_COLUMNS} FROM {_TABLE} WHERE fact_id = %s
                ORDER BY revision DESC LIMIT %s OFFSET %s""",
                (fact_id, limit, offset),
            )
        else:
            cursor.execute(
                f"""SELECT {_COLUMNS} FROM {_TABLE}
                WHERE subject_type = 'etf' AND subject_key = %s
                ORDER BY recorded_at DESC, fact_id, revision DESC LIMIT %s OFFSET %s""",
                (validate_etf_code(subject_key), limit, offset),
            )
        return [_revision(row) for row in cursor.fetchall()]


def read_fact_revisions(
    db: connection, revisions: Sequence[tuple[str, int]]
) -> tuple[FactRevision, ...]:
    """Read the exact historical versions named in a Check result."""
    if not revisions:
        return ()
    ids, versions = zip(*revisions, strict=True)
    with db.cursor(cursor_factory=RealDictCursor) as cursor:
        cursor.execute(
            f"""
            SELECT {_COLUMNS} FROM {_TABLE}
            WHERE (fact_id, revision) IN (
                SELECT * FROM unnest(%s::uuid[], %s::int[])
            )
            """,
            (list(ids), list(versions)),
        )
        return tuple(_revision(row) for row in cursor.fetchall())


def fund_trade_fact_id(day: date, code: str) -> str:
    return str(uuid5(
        NAMESPACE_URL,
        f"urn:goldenshare:listed-fund:fund-daily-exchange-trade:{day}:{code}",
    ))


def read_latest_fund_trade_facts(
    db: connection, day: date, codes: Sequence[str]
) -> dict[str, FactRevision]:
    if not codes:
        return {}
    ids = {fund_trade_fact_id(day, code): code for code in codes}
    with db.cursor(cursor_factory=RealDictCursor) as cursor:
        cursor.execute(
            f"""
            SELECT DISTINCT ON (confirmed_business_facts.fact_id) {_COLUMNS} FROM {_TABLE}
            WHERE confirmed_business_facts.fact_id = ANY(%s::uuid[])
            ORDER BY confirmed_business_facts.fact_id, revision DESC
            """,
            (list(ids),),
        )
        return {ids[row["fact_id"]]: _revision(row) for row in cursor.fetchall()}


def _current_revision(cursor, fact_id: str) -> FactRevision:
    cursor.execute(
        f"""SELECT {_COLUMNS} FROM {_TABLE} WHERE fact_id = %s
        ORDER BY revision DESC LIMIT 1""",
        (fact_id,),
    )
    row = cursor.fetchone()
    if row is None:
        raise ConfirmedFactsError("找不到指定的事实。")
    return _revision(row)


def _same_details(fact: FactRevision, details: FactDetails) -> bool:
    return (
        fact.effective_from == _start_of_day(details.effective_from)
        and fact.effective_until == _start_of_day(details.effective_until)
        and fact.evidence == details.evidence
        and fact.reason == details.reason
    )


def _overlapping_etf_facts(cursor, subject_key, fact_type, details):
    return _effective_facts(
        cursor,
        subject_type="etf",
        fact_types=(fact_type,),
        start=_start_of_day(details.effective_from),
        end=_start_of_day(details.effective_until),
        subject_keys=[subject_key],
    )


def _append_revision(
    cursor,
    *,
    fact_id: str,
    revision: int,
    action: str,
    subject_key: str,
    fact_type: FactType,
    effective_from: datetime,
    effective_until: datetime | None,
    evidence: tuple[Evidence | dict, ...],
    reason: str,
    subject_type: str = "etf",
) -> FactRevision:
    cursor.execute(
        f"""
        INSERT INTO {_TABLE} (
            fact_id, revision, action, subject_type, subject_key, fact_type,
            time_precision, effective_from, effective_until, evidence, reason
        ) VALUES (%s, %s, %s, %s, %s, %s, 'day', %s, %s, %s, %s)
        RETURNING {_COLUMNS}
        """,
        (
            fact_id,
            revision,
            action,
            subject_type,
            subject_key,
            fact_type,
            effective_from,
            effective_until,
            Json([asdict(entry) if isinstance(entry, Evidence) else entry for entry in evidence]),
            reason,
        ),
    )
    return _revision(cursor.fetchone())


def register_fact(
    db: connection, *, subject_key: str, fact_type: FactType, details: FactDetails
) -> FactRevision:
    subject_key = validate_etf_code(subject_key)
    fact_type = FactType(fact_type)
    if fact_type not in ANNOUNCEMENT_FACT_TYPES:
        raise ConfirmedFactsError("交易所成交证据须使用专用登记命令。")
    with db.cursor(cursor_factory=RealDictCursor) as cursor:
        for fact in _overlapping_etf_facts(cursor, subject_key, fact_type, details):
            if _same_details(fact, details):
                return fact
            raise ConfirmedFactsError(
                "已有同类事实的生效日期重叠，请核对后更正原记录。"
            )
        return _append_revision(
            cursor,
            fact_id=str(uuid4()),
            revision=1,
            action="confirm",
            subject_key=subject_key,
            fact_type=fact_type,
            effective_from=_start_of_day(details.effective_from),
            effective_until=_start_of_day(details.effective_until),
            evidence=details.evidence,
            reason=details.reason,
        )


def correct_fact(
    db: connection, *, fact_id: str, expected_revision: int, details: FactDetails
) -> FactRevision:
    with db.cursor(cursor_factory=RealDictCursor) as cursor:
        current = _current_revision(cursor, fact_id)
        if current.subject_type != "etf":
            raise ConfirmedFactsError("该事实须使用专用更正命令。")
        if current.action == "revoke":
            raise ConfirmedFactsError("该事实已撤销，请重新登记。")
        if _same_details(current, details):
            return current
        if current.revision != expected_revision:
            raise ConfirmedFactsError("事实版本已变化，请查看最新记录后更正。")
        overlapping = _overlapping_etf_facts(
            cursor, current.subject_key, current.fact_type, details
        )
        if any(fact.fact_id != current.fact_id for fact in overlapping):
            raise ConfirmedFactsError("更正的生效日期与另一条同类事实重叠。")
        return _append_revision(
            cursor,
            fact_id=current.fact_id,
            revision=current.revision + 1,
            action="correct",
            subject_key=current.subject_key,
            fact_type=current.fact_type,
            effective_from=_start_of_day(details.effective_from),
            effective_until=_start_of_day(details.effective_until),
            evidence=details.evidence,
            reason=details.reason,
        )


def revoke_fact(
    db: connection,
    *,
    fact_id: str,
    expected_revision: int,
    reason: str,
    evidence: tuple[Evidence, ...] = (),
) -> FactRevision:
    if not reason.strip():
        raise ConfirmedFactsError("请填写撤销说明。")
    with db.cursor(cursor_factory=RealDictCursor) as cursor:
        current = _current_revision(cursor, fact_id)
        if current.subject_type != "etf":
            raise ConfirmedFactsError("该事实须使用专用撤销命令。")
        if current.action == "revoke":
            return current
        if current.revision != expected_revision:
            raise ConfirmedFactsError("事实版本已变化，请查看最新记录后撤销。")
        return _append_revision(
            cursor,
            fact_id=current.fact_id,
            revision=current.revision + 1,
            action="revoke",
            subject_key=current.subject_key,
            fact_type=current.fact_type,
            effective_from=current.effective_from,
            effective_until=current.effective_until,
            evidence=evidence,
            reason=reason,
        )


def _same_trade_evidence(current: FactRevision, entries: tuple[dict, ...]) -> bool:
    fields = ("source", "trade_status", "official_date_or_time", "source_fields")
    if current.action == "revoke" or len(current.evidence) != len(entries):
        return False
    if current.fact_type == FactType.FUND_DAILY_MINUTE_ZERO:
        return current.evidence == entries
    for previous, incoming in zip(current.evidence, entries, strict=True):
        if not isinstance(previous, dict) or any(
            previous.get(field) != incoming.get(field) for field in fields
        ):
            return False
        previous_names = previous.get("close_proof", {}).get("fund_basic_names")
        if previous_names is not None and previous_names != incoming.get("close_proof", {}).get(
            "fund_basic_names"
        ):
            return False
    return True


def record_fund_trade_fact(
    db: connection,
    *,
    day: date,
    code: str,
    evidence: tuple[dict, ...],
    expected_revision: int | None = None,
) -> tuple[FactRevision, str]:
    """Commit one already validated observation or return its identical revision."""
    minute = any(entry.get("source") in MINUTE_SOURCES for entry in evidence)
    if minute and (expected_revision is not None or not valid_minute_receipt(evidence, day, code)):
        raise ConfirmedFactsError("历史分钟线只能凭完整的同日证据首次登记。")
    fact_id = fund_trade_fact_id(day, code)
    current = read_latest_fund_trade_facts(db, day, (code,)).get(code)
    if current is not None:
        _require_fund_trade_fact(current)
        if _same_trade_evidence(current, evidence):
            return current, "reused"
        if current.revision != expected_revision:
            raise ConfirmedFactsError("成交证据已登记或版本已变化，请核对后更正。")
    elif expected_revision is not None:
        raise ConfirmedFactsError("找不到待更正的成交证据。")

    action = "confirm" if current is None else "correct"
    reason = "已核实的交易所收市行情"
    if minute:
        reason = OPERATOR_REASON if evidence[0]["source"] == OPERATOR_SOURCE else "依据历史分钟线判定零成交"
    with db.cursor(cursor_factory=RealDictCursor) as cursor:
        fact = _append_revision(
            cursor,
            fact_id=fact_id,
            revision=1 if current is None else current.revision + 1,
            action=action,
            subject_type=LISTED_FUND,
            subject_key=code,
            fact_type=FactType.FUND_DAILY_MINUTE_ZERO if minute else FactType.FUND_DAILY_EXCHANGE_TRADE,
            effective_from=_start_of_day(day),
            effective_until=_start_of_day(day + timedelta(days=1)),
            evidence=evidence,
            reason=reason,
        )
    return fact, action


def _fund_trade_writer_dsn() -> str:
    settings = psycopg2.extensions.parse_dsn(os.environ[READ_URL])
    if settings.get("host") != "/tmp" or settings.get("user") != "dg_confirmed_facts_reader":
        raise ConfirmedFactsError("自动登记须使用本机事实登记库的套接字和独立身份。")
    return psycopg2.extensions.make_dsn(
        host=settings["host"], port=settings["port"], dbname=settings["dbname"],
        user="dg_confirmed_facts_maint_congming",
        passfile=str(Path(os.environ["DAGSTER_HOME"]) / "confirmed-facts-maintenance.pgpass"),
    )


def record_today_fund_trade(
    *, day: date, code: str, evidence: tuple[dict, ...],
) -> FactRevision:
    """Use the local maintenance passfile only for a validated first observation."""
    if any(entry.get("source") in MINUTE_SOURCES for entry in evidence):
        raise ConfirmedFactsError("每日自动登记只接受交易所证据。")
    if day != datetime.now(SHANGHAI).date():
        raise ConfirmedFactsError("自动首次登记只适用于上海时间当日。")
    with _local_transaction(_fund_trade_writer_dsn(), writable=True, env_name="基金成交首次登记") as db:
        fact, _ = record_fund_trade_fact(db, day=day, code=code, evidence=evidence)
    return fact


def read_matching_fund_trade_fact(
    db: connection, *, day: date, code: str, evidence: tuple[dict, ...]
) -> FactRevision | None:
    current = read_latest_fund_trade_facts(db, day, (code,)).get(code)
    if current is not None and _same_trade_evidence(current, evidence):
        _require_fund_trade_fact(current)
        return current
    return None


def _require_fund_trade_fact(fact: FactRevision) -> None:
    if fact.subject_type != LISTED_FUND or fact.fact_type not in TRADE_FACT_TYPES:
        raise ConfirmedFactsError("事实编号不是基金日线成交证据。")


def revoke_fund_trade_fact(
    db: connection, *, fact_id: str, expected_revision: int, reason: str
) -> tuple[FactRevision, str]:
    if not reason.strip():
        raise ConfirmedFactsError("请填写撤销说明。")
    with db.cursor(cursor_factory=RealDictCursor) as cursor:
        current = _current_revision(cursor, fact_id)
        _require_fund_trade_fact(current)
        if current.action == "revoke":
            return current, "reused"
        if current.revision != expected_revision:
            raise ConfirmedFactsError("成交证据版本已变化，请核对后撤销。")
        return _append_revision(
            cursor,
            fact_id=fact_id,
            revision=current.revision + 1,
            action="revoke",
            subject_type=LISTED_FUND,
            subject_key=current.subject_key,
            fact_type=current.fact_type,
            effective_from=current.effective_from,
            effective_until=current.effective_until,
            evidence=(),
            reason=reason,
        ), "revoke"


def resolve_fund_status(
    *,
    subject_key: str,
    business_date: date,
    source_status: str | None,
    effective_facts: Sequence[FactRevision],
) -> FundStatus:
    by_type = {fact.fact_type: fact for fact in effective_facts}
    delisted = by_type.get(FactType.FUND_DELISTED)
    if delisted is not None:
        return FundStatus(subject_key, business_date, source_status, "退市", delisted)
    liquidation = by_type.get(FactType.FUND_LIQUIDATION_STARTED)
    if liquidation is not None:
        return FundStatus(
            subject_key, business_date, source_status, "清算中", liquidation
        )
    status = {"L": "上市", "P": "待上市", "D": "退市"}.get(source_status, "待核实")
    return FundStatus(subject_key, business_date, source_status, status, None)
