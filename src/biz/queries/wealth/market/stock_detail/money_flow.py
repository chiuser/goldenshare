"""Production stock money flow, projected by the composite primary key."""

from collections.abc import Mapping
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.foundation.clients.local_lake.stock_money_flow_reader import AMOUNT_COLUMNS
from src.foundation.models.core.equity_moneyflow import EquityMoneyflow


def read_stock_money_flow(
    session: Session, ts_code: str, trade_date: date,
) -> Mapping[str, Decimal | None] | None:
    statement = select(*(getattr(EquityMoneyflow, key) for key in AMOUNT_COLUMNS)).where(
        EquityMoneyflow.ts_code == ts_code, EquityMoneyflow.trade_date == trade_date,
    )
    return session.execute(statement).mappings().one_or_none()
