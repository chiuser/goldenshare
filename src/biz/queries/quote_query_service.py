from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlalchemy import and_, desc, func, select
from sqlalchemy.orm import Session

from src.foundation.clients.reference_data import local_reference_data
from src.foundation.models.core_serving.etf_basic import EtfBasic
from src.foundation.models.core_serving.index_basic import IndexBasic
from src.foundation.models.core_serving.kpl_concept_cons import KplConceptCons
from src.foundation.models.core_serving.security_serving import Security
from src.foundation.models.core_serving.ths_member import ThsMember
from src.foundation.models.core_serving.trade_calendar import TradeCalendar
from src.foundation.models.core_serving.dc_member import DcMember
from src.foundation.models.core_serving.dc_index import DcIndex
from src.biz.schemas.quote import (
    MarketTradeCalendarItem,
    MarketTradeCalendarResponse,
    QuoteAnnouncementsCapability,
    QuoteAnnouncementsResponse,
    QuoteRelatedInfoCapability,
    QuoteRelatedInfoItem,
    QuoteRelatedInfoResponse,
)


@dataclass
class ResolvedInstrument:
    ts_code: str
    symbol: str
    market: str
    security_type: str
    name: str | None
    exchange: str | None
    industry: str | None
    list_status: str | None


class QuoteQueryService:
    def resolve_instrument(
        self,
        session: Session,
        *,
        ts_code: str | None,
        symbol: str | None,
        market: str | None,
        security_type: str | None,
    ) -> ResolvedInstrument:
        normalized_security_type = (security_type or "").strip().lower() or None
        normalized_ts_code = (ts_code or "").strip().upper() or None
        normalized_symbol = (symbol or "").strip().upper() or None
        normalized_market = (market or "").strip().upper() or None

        if normalized_ts_code is None:
            if normalized_symbol is None:
                raise ValueError("请提供 ts_code 或 symbol")
            if "." in normalized_symbol:
                normalized_ts_code = normalized_symbol
            else:
                if normalized_market is None:
                    raise ValueError("使用 symbol 查询时请同时提供 market")
                normalized_ts_code = f"{normalized_symbol}.{normalized_market}"

        if "." in normalized_ts_code:
            inferred_symbol, inferred_market = normalized_ts_code.split(".", 1)
        else:
            inferred_symbol, inferred_market = normalized_ts_code, (normalized_market or "")
        normalized_symbol = inferred_symbol
        normalized_market = inferred_market

        if normalized_security_type == "stock" or normalized_security_type is None:
            reference = local_reference_data(session)
            security = reference.security.get(ts_code=normalized_ts_code) if reference is not None else session.scalar(
                select(Security).where(Security.ts_code == normalized_ts_code).limit(1)
            )
            if security is not None:
                return ResolvedInstrument(
                    ts_code=security.ts_code,
                    symbol=security.symbol or normalized_symbol,
                    market=(security.ts_code.split(".", 1)[1] if "." in security.ts_code else normalized_market),
                    security_type="stock",
                    name=security.name,
                    exchange=security.exchange,
                    industry=security.industry,
                    list_status=security.list_status,
                )
            if normalized_security_type == "stock":
                raise ValueError(f"未找到股票标的：{normalized_ts_code}")

        if normalized_security_type == "index" or normalized_security_type is None:
            index = session.scalar(
                select(IndexBasic).where(IndexBasic.ts_code == normalized_ts_code).limit(1)
            )
            if index is not None:
                return ResolvedInstrument(
                    ts_code=index.ts_code,
                    symbol=index.ts_code.split(".", 1)[0],
                    market=(index.ts_code.split(".", 1)[1] if "." in index.ts_code else normalized_market),
                    security_type="index",
                    name=index.name,
                    exchange=index.market,
                    industry=index.category,
                    list_status=None,
                )
            if normalized_security_type == "index":
                raise ValueError(f"未找到指数标的：{normalized_ts_code}")

        if normalized_security_type == "etf" or normalized_security_type is None:
            etf = session.scalar(
                select(EtfBasic).where(EtfBasic.ts_code == normalized_ts_code).limit(1)
            )
            if etf is not None:
                return ResolvedInstrument(
                    ts_code=etf.ts_code,
                    symbol=etf.ts_code.split(".", 1)[0],
                    market=(etf.ts_code.split(".", 1)[1] if "." in etf.ts_code else normalized_market),
                    security_type="etf",
                    name=etf.cname or etf.csname or etf.extname,
                    exchange=etf.exchange,
                    industry=etf.etf_type,
                    list_status=etf.list_status,
                )
            if normalized_security_type == "etf":
                raise ValueError(f"未找到 ETF 标的：{normalized_ts_code}")

        raise ValueError(f"无法识别标的：{normalized_ts_code}")

    def build_related_info(
        self,
        session: Session,
        *,
        instrument: ResolvedInstrument,
    ) -> QuoteRelatedInfoResponse:
        items: list[QuoteRelatedInfoItem] = []
        if instrument.security_type == "stock" and instrument.industry:
            items.append(
                QuoteRelatedInfoItem(
                    type="industry",
                    title="行业",
                    value=instrument.industry,
                    action_target=None,
                )
            )

        concept_names = self._load_concepts(session, ts_code=instrument.ts_code, security_type=instrument.security_type)
        for name in concept_names[:8]:
            items.append(
                QuoteRelatedInfoItem(
                    type="concept",
                    title="概念",
                    value=name,
                    action_target=f"CONCEPT:{name}",
                )
            )

        return QuoteRelatedInfoResponse(
            items=items,
            capability=QuoteRelatedInfoCapability(related_etf="not_available_in_v1"),
        )

    def build_announcements_placeholder(self) -> QuoteAnnouncementsResponse:
        return QuoteAnnouncementsResponse(
            items=[],
            capability=QuoteAnnouncementsCapability(
                status="placeholder",
                reason="announcement_source_not_ready",
            ),
        )

    def build_trade_calendar(
        self,
        session: Session,
        *,
        exchange: str,
        start_date: date,
        end_date: date,
    ) -> MarketTradeCalendarResponse:
        reference = local_reference_data(session)
        if reference is not None:
            rows = reference.calendar.range_rows(exchange=exchange, start=start_date, end=end_date)
        else:
            rows = session.scalars(
                select(TradeCalendar)
                .where(
                    TradeCalendar.exchange == exchange,
                    TradeCalendar.trade_date >= start_date,
                    TradeCalendar.trade_date <= end_date,
                )
                .order_by(TradeCalendar.trade_date.asc())
            ).all()
        return MarketTradeCalendarResponse(
            exchange=exchange,
            items=[
                MarketTradeCalendarItem(
                    trade_date=row.trade_date,
                    is_open=row.is_open,
                    pretrade_date=row.pretrade_date,
                )
                for row in rows
            ],
        )

    def _load_concepts(self, session: Session, *, ts_code: str, security_type: str) -> list[str]:
        if security_type != "stock":
            return []
        concepts: list[str] = []
        seen: set[str] = set()

        ths_rows = session.scalars(
            select(ThsMember)
            .where(ThsMember.ts_code == ts_code)
            .order_by(desc(ThsMember.updated_at))
            .limit(20)
        ).all()
        for row in ths_rows:
            name = (row.con_name or "").strip()
            if name and name not in seen:
                concepts.append(name)
                seen.add(name)

        latest_dc_date = session.scalar(
            select(func.max(DcMember.trade_date)).where(DcMember.ts_code == ts_code)
        )
        if latest_dc_date is not None:
            dc_rows = session.execute(
                select(DcIndex.name)
                .select_from(DcMember)
                .join(
                    DcIndex,
                    and_(
                        DcMember.con_code == DcIndex.ts_code,
                        DcMember.trade_date == DcIndex.trade_date,
                    ),
                )
                .where(
                    DcMember.ts_code == ts_code,
                    DcMember.trade_date == latest_dc_date,
                )
                .order_by(DcIndex.name.asc())
                .limit(20)
            ).all()
            for item in dc_rows:
                name = (item[0] or "").strip()
                if name and name not in seen:
                    concepts.append(name)
                    seen.add(name)

        latest_kpl_date = session.scalar(
            select(func.max(KplConceptCons.trade_date)).where(KplConceptCons.ts_code == ts_code)
        )
        if latest_kpl_date is not None:
            kpl_rows = session.scalars(
                select(KplConceptCons)
                .where(
                    KplConceptCons.ts_code == ts_code,
                    KplConceptCons.trade_date == latest_kpl_date,
                )
                .order_by(KplConceptCons.con_name.asc())
                .limit(20)
            ).all()
            for row in kpl_rows:
                name = (row.con_name or "").strip()
                if name and name not in seen:
                    concepts.append(name)
                    seen.add(name)

        return concepts
