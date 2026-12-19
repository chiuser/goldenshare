from collections.abc import Mapping
from datetime import date
from decimal import Decimal

from src.biz.schemas.wealth.market.stock_money_flow.dto import FlowDirection, OrderSizeFlow, StockMoneyFlow
from src.foundation.clients.local_lake.stock_money_flow_reader import SIZES


def _direction(value: Decimal | None) -> FlowDirection:
    if value is None:
        return "UNKNOWN"
    if value == 0:
        return "FLAT"
    return "UP" if value > 0 else "DOWN"


def build_stock_money_flow(
    ts_code: str, trade_date: date, amounts: Mapping[str, Decimal | None] | None,
) -> StockMoneyFlow:
    if amounts is None:
        return StockMoneyFlow(
            tsCode=ts_code, tradeDate=trade_date, status="EMPTY", netAmount=None, direction="UNKNOWN", rows=[],
        )

    pairs = {size: (amounts[f"buy_{size}_amount"], amounts[f"sell_{size}_amount"]) for size in SIZES}
    nets, turnover = {}, {}
    for size, (buy, sell) in pairs.items():
        if buy is not None and sell is not None:
            nets[size] = buy - sell
            turnover[size] = buy + sell
    maximum = max(map(abs, nets.values()), default=Decimal(0))
    # A missing side invalidates the denominator for every slice, even the complete ones.
    complete = len(turnover) == len(SIZES)
    gross = sum(turnover.values()) if complete else None
    rows = []
    for size, (buy, sell) in pairs.items():
        net = nets.get(size)
        bar = None if net is None else (100 * abs(net) / maximum if maximum else 0)
        share = 100 * turnover[size] / gross if gross is not None and gross > 0 else None
        rows.append(OrderSizeFlow(
            size=size, buyAmount=buy, sellAmount=sell, netAmount=net,
            direction=_direction(net), barPercent=bar, sharePercent=share,
        ))

    # The provider's net inflow is independent of the four order-size differences.
    total = amounts["net_mf_amount"]
    return StockMoneyFlow(
        tsCode=ts_code, tradeDate=trade_date, netAmount=total, direction=_direction(total),
        status="READY" if complete and total is not None else "PARTIAL", rows=rows,
    )
