"""PostgreSQL evidence from the ETF monitor's end-of-day archive."""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import BigInteger, Date, DateTime, ForeignKey, Integer, JSON, Numeric, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.foundation.models.base import Base


_DOCUMENT = JSON().with_variant(JSONB(), "postgresql")
_TABLE_ARGS = {"schema": "ops", "postgresql_tablespace": "gs_raw_cold_hdd"}
_DAY = "ops.etf_minute_monitor_day_archive.trade_date"


class EtfMinuteMonitorDayArchive(Base):
    __tablename__ = "etf_minute_monitor_day_archive"
    __table_args__ = _TABLE_ARGS

    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    source_mode: Mapped[str] = mapped_column(String(16))
    coverage: Mapped[str] = mapped_column(String(16))
    baseline_id: Mapped[str] = mapped_column(String(64))
    monitor_revision: Mapped[int] = mapped_column(BigInteger)
    immutable_digest: Mapped[str] = mapped_column(String(64))
    digest: Mapped[str] = mapped_column(String(64))
    bar_count: Mapped[int] = mapped_column(Integer)
    decision_count: Mapped[int] = mapped_column(Integer)
    delivery_count: Mapped[int] = mapped_column(Integer)
    evidence: Mapped[dict] = mapped_column(_DOCUMENT)
    archived_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class EtfRealtimeMinuteBarArchive(Base):
    __tablename__ = "etf_realtime_minute_bar_archive"
    __table_args__ = _TABLE_ARGS

    trade_date: Mapped[date] = mapped_column(ForeignKey(_DAY), primary_key=True)
    freq: Mapped[str] = mapped_column(String(8), primary_key=True)
    minute_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    ts_code: Mapped[str] = mapped_column(String(16), primary_key=True)
    open: Mapped[Decimal | None] = mapped_column(Numeric)
    close: Mapped[Decimal | None] = mapped_column(Numeric)
    high: Mapped[Decimal | None] = mapped_column(Numeric)
    low: Mapped[Decimal | None] = mapped_column(Numeric)
    vol: Mapped[Decimal | None] = mapped_column(Numeric)
    amount_yuan: Mapped[Decimal] = mapped_column(Numeric)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    source_api: Mapped[str] = mapped_column(String(32))


class EtfMinuteMonitorDecisionArchive(Base):
    __tablename__ = "etf_minute_monitor_decision_archive"
    __table_args__ = _TABLE_ARGS

    trade_date: Mapped[date] = mapped_column(ForeignKey(_DAY), primary_key=True)
    minute_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    deadline_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    source_state: Mapped[str] = mapped_column(String(24))
    settlement: Mapped[str] = mapped_column(String(24))
    evidence: Mapped[dict] = mapped_column(_DOCUMENT)
    late: Mapped[dict] = mapped_column(_DOCUMENT)
    late_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EtfMinuteMonitorDeliveryArchive(Base):
    __tablename__ = "etf_minute_monitor_delivery_archive"
    __table_args__ = _TABLE_ARGS

    trade_date: Mapped[date] = mapped_column(ForeignKey(_DAY), primary_key=True)
    minute_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    target_ref: Mapped[str] = mapped_column(String(32), primary_key=True)
    status: Mapped[str] = mapped_column(String(24))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    monitor_revision: Mapped[int] = mapped_column(BigInteger)
    card_sha256: Mapped[str] = mapped_column(String(64))
    evidence: Mapped[dict] = mapped_column(_DOCUMENT)
