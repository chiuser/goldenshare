from datetime import date
from functools import partial

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from src.app.auth.dependencies import require_quote_access
from src.app.dependencies import get_db_session
from src.biz.queries.wealth.market.stock_detail.money_flow import read_stock_money_flow
from src.biz.schemas.wealth.market.stock_money_flow.dto import StockMoneyFlow
from src.biz.services.wealth.market.stock_detail.money_flow import build_stock_money_flow
from src.foundation.clients.local_lake.stock_money_flow_reader import StockMoneyFlowLakeReader


def _database_reader(session: Session = Depends(get_db_session)):
    return partial(read_stock_money_flow, session)


def build_router(*, reader: StockMoneyFlowLakeReader | None) -> APIRouter:
    router = APIRouter(prefix="/wealth/market/stock-detail", tags=["wealth-market"])

    def lake_reader():
        return reader.read

    @router.get("/money-flow", dependencies=[Depends(require_quote_access)])
    def get_stock_money_flow(
        ts_code: str = Query(alias="tsCode", min_length=1),
        trade_date: date = Query(alias="tradeDate"),
        read=Depends(lake_reader if reader is not None else _database_reader),
    ) -> StockMoneyFlow:
        code = ts_code.strip().upper()
        return build_stock_money_flow(code, trade_date, read(code, trade_date))

    return router
