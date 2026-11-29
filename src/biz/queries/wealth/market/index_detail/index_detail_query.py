from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import and_, case, desc, func, select
from sqlalchemy.orm import Session

from src.foundation.models.core.equity_suspend_d import EquitySuspendD
from src.foundation.models.core.index_basic import IndexBasic
from src.foundation.models.core.index_daily_basic import IndexDailyBasic
from src.foundation.models.core.index_weight import IndexWeight
from src.foundation.models.core_serving.equity_daily_bar import EquityDailyBar
from src.foundation.models.core_serving.index_daily_serving import IndexDailyServing
from src.foundation.clients.reference_data_relations import security_relation
from src.foundation.clients.technical_indicator_stock_daily import prod_index_daily_origin


_A_SHARE_EXCHANGES = ("SSE", "SZSE", "BSE")


def _a_share_security_conditions(security) -> tuple[Any, ...]:
    return (
        security.c.security_type == "EQUITY",
        security.c.exchange.in_(_A_SHARE_EXCHANGES),
        security.c.curr_type == "CNY",
    )


def _resolved_constituent_pct_chg(*, contribution_trade_date: date) -> Any:
    is_suspended = (
        select(EquitySuspendD.id)
        .where(
            EquitySuspendD.ts_code == IndexWeight.con_code,
            EquitySuspendD.trade_date == contribution_trade_date,
            EquitySuspendD.suspend_type == "S",
        )
        .exists()
    )
    return case(
        (EquityDailyBar.pct_chg.is_not(None), EquityDailyBar.pct_chg),
        (is_suspended, 0),
        else_=None,
    )


class IndexDetailQuery:
    """Read index-detail facts with explicit field projections."""

    def load_identity(self, session: Session, *, ts_code: str) -> dict[str, Any] | None:
        statement = select(
            IndexBasic.ts_code,
            IndexBasic.name,
            IndexBasic.market,
            IndexBasic.publisher,
            IndexBasic.category,
        ).where(IndexBasic.ts_code == ts_code)
        row = session.execute(statement).mappings().first()
        return dict(row) if row is not None else None

    def load_latest_quote(
        self,
        session: Session,
        *,
        ts_code: str,
        expected_trade_date: date,
    ) -> dict[str, Any] | None:
        origin = prod_index_daily_origin(ts_code)
        if expected_trade_date < origin:
            return None
        statement = (
            select(
                IndexDailyServing.ts_code,
                IndexDailyServing.trade_date,
                IndexDailyServing.open,
                IndexDailyServing.high,
                IndexDailyServing.low,
                IndexDailyServing.close,
                IndexDailyServing.pre_close,
                IndexDailyServing.change_amount,
                IndexDailyServing.pct_chg,
                IndexDailyServing.vol,
                IndexDailyServing.amount,
            )
            .where(
                IndexDailyServing.ts_code == ts_code,
                IndexDailyServing.trade_date.between(origin, expected_trade_date),
            )
            .order_by(desc(IndexDailyServing.trade_date))
            .limit(1)
        )
        row = session.execute(statement).mappings().one_or_none()
        return dict(row) if row is not None else None

    def load_daily_basic(
        self,
        session: Session,
        *,
        ts_code: str,
        trade_date: date,
    ) -> dict[str, Any] | None:
        statement = select(
            IndexDailyBasic.trade_date,
            IndexDailyBasic.pe,
            IndexDailyBasic.pe_ttm,
            IndexDailyBasic.pb,
            IndexDailyBasic.turnover_rate,
            IndexDailyBasic.float_mv,
            IndexDailyBasic.total_mv,
        ).where(
            IndexDailyBasic.ts_code == ts_code,
            IndexDailyBasic.trade_date == trade_date,
        )
        row = session.execute(statement).mappings().first()
        return dict(row) if row is not None else None

    def load_weight_trade_date(
        self,
        session: Session,
        *,
        ts_code: str,
        contribution_trade_date: date,
    ) -> date | None:
        return session.scalar(
            select(func.max(IndexWeight.trade_date)).where(
                IndexWeight.index_code == ts_code,
                IndexWeight.trade_date <= contribution_trade_date,
            )
        )

    def load_breadth(
        self,
        session: Session,
        *,
        ts_code: str,
        contribution_trade_date: date,
        weight_trade_date: date,
    ) -> dict[str, int]:
        security = security_relation(
            session, columns=("ts_code", "security_type", "exchange", "curr_type"), codes=select(IndexWeight.con_code).where(
                IndexWeight.index_code == ts_code, IndexWeight.trade_date == weight_trade_date,
            ).distinct(),
        )
        resolved_pct_chg = _resolved_constituent_pct_chg(
            contribution_trade_date=contribution_trade_date
        )
        statement = (
            select(
                func.count().label("total_count"),
                func.count(resolved_pct_chg).label("matched_count"),
                func.sum(case((resolved_pct_chg > 0, 1), else_=0)).label("up_count"),
                func.sum(case((resolved_pct_chg == 0, 1), else_=0)).label("flat_count"),
                func.sum(case((resolved_pct_chg < 0, 1), else_=0)).label("down_count"),
            )
            .select_from(IndexWeight)
            .join(
                security,
                and_(
                    security.c.ts_code == IndexWeight.con_code,
                    *_a_share_security_conditions(security),
                ),
            )
            .outerjoin(
                EquityDailyBar,
                and_(
                    EquityDailyBar.ts_code == IndexWeight.con_code,
                    EquityDailyBar.trade_date == contribution_trade_date,
                ),
            )
            .where(
                IndexWeight.index_code == ts_code,
                IndexWeight.trade_date == weight_trade_date,
            )
        )
        row = session.execute(statement).mappings().one()
        return {
            "total_count": int(row["total_count"] or 0),
            "matched_count": int(row["matched_count"] or 0),
            "up_count": int(row["up_count"] or 0),
            "flat_count": int(row["flat_count"] or 0),
            "down_count": int(row["down_count"] or 0),
        }

    def load_latest_daily_date(
        self,
        session: Session,
        *,
        ts_code: str,
        end_date: date,
    ) -> date | None:
        return session.scalar(
            select(func.max(IndexDailyServing.trade_date)).where(
                IndexDailyServing.ts_code == ts_code,
                IndexDailyServing.trade_date <= end_date,
            )
        )

    def load_latest_daily_anchor(
        self,
        session: Session,
        *,
        ts_code: str,
        expected_trade_date: date,
    ) -> dict[str, Any] | None:
        statement = (
            select(IndexDailyServing.trade_date, IndexDailyServing.pre_close)
            .where(
                IndexDailyServing.ts_code == ts_code,
                IndexDailyServing.trade_date <= expected_trade_date,
            )
            .order_by(desc(IndexDailyServing.trade_date))
            .limit(1)
        )
        row = session.execute(statement).mappings().first()
        return dict(row) if row is not None else None

    def load_weight_batch_stats(
        self,
        session: Session,
        *,
        ts_code: str,
        weight_trade_date: date,
    ) -> dict[str, int]:
        security = security_relation(
            session, columns=("ts_code", "security_type", "exchange", "curr_type"), codes=select(IndexWeight.con_code).where(
                IndexWeight.index_code == ts_code, IndexWeight.trade_date == weight_trade_date,
            ).distinct(),
        )
        statement = (
            select(
                func.count().label("total_count"),
                func.count(IndexWeight.weight).label("weight_count"),
                func.count(func.distinct(IndexWeight.con_code)).label("distinct_constituent_count"),
            )
            .select_from(IndexWeight)
            .join(
                security,
                and_(
                    security.c.ts_code == IndexWeight.con_code,
                    *_a_share_security_conditions(security),
                ),
            )
            .where(
                IndexWeight.index_code == ts_code,
                IndexWeight.trade_date == weight_trade_date,
            )
        )
        row = session.execute(statement).mappings().one()
        return {
            "total_count": int(row["total_count"] or 0),
            "weight_count": int(row["weight_count"] or 0),
            "distinct_constituent_count": int(row["distinct_constituent_count"] or 0),
        }

    def load_weight_rows(
        self,
        session: Session,
        *,
        ts_code: str,
        contribution_trade_date: date,
        weight_trade_date: date,
    ) -> list[dict[str, Any]]:
        security = security_relation(
            session, columns=("ts_code", "security_type", "exchange", "curr_type", "name"),
            codes=select(IndexWeight.con_code).where(
                IndexWeight.index_code == ts_code, IndexWeight.trade_date == weight_trade_date,
            ).distinct(),
        )
        resolved_pct_chg = _resolved_constituent_pct_chg(
            contribution_trade_date=contribution_trade_date
        )
        statement = (
            select(
                IndexWeight.con_code,
                IndexWeight.weight,
                security.c.name,
                resolved_pct_chg.label("pct_chg"),
            )
            .select_from(IndexWeight)
            .join(
                security,
                and_(
                    security.c.ts_code == IndexWeight.con_code,
                    *_a_share_security_conditions(security),
                ),
            )
            .outerjoin(
                EquityDailyBar,
                and_(
                    EquityDailyBar.ts_code == IndexWeight.con_code,
                    EquityDailyBar.trade_date == contribution_trade_date,
                ),
            )
            .where(
                IndexWeight.index_code == ts_code,
                IndexWeight.trade_date == weight_trade_date,
            )
        )
        return [dict(row) for row in session.execute(statement).mappings().all()]
