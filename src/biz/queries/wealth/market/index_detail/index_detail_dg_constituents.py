"""Combine one selected DG index weight batch with its A-share trading facts."""

from datetime import date
from decimal import Decimal
from typing import TypedDict

from src.biz.services.wealth.market.index_detail.index_detail_universe import IndexDetailQueryError
from src.foundation.clients.local_lake.index_constituent_lake_reader import (
    IndexConstituentLakeReader, IndexConstituentLakeSourceError,
)
from src.foundation.clients.local_lake.index_weight_reader import IndexWeightLakeReader, IndexWeightLakeSourceError
from src.foundation.clients.reference_data import ReferenceDataReadError, SecurityReferenceReader


class IndexConstituentRow(TypedDict):
    con_code: str
    name: str | None
    weight: Decimal | None
    pct_chg: float | None


class IndexDetailDgConstituents:
    def __init__(
        self, weights: IndexWeightLakeReader, constituent: IndexConstituentLakeReader,
        security: SecurityReferenceReader,
    ) -> None:
        self._weights = weights
        self._constituent = constituent
        self._security = security

    def load_dg_constituents(
        self, ts_code: str, *, trade_date: date,
    ) -> tuple[date | None, list[IndexConstituentRow]]:
        try:
            batch = self._weights.read_latest_batch(ts_code, trade_date=trade_date)
            if batch is None:
                return None, []
            weight_date, weights = batch
            identities = self._security.project_by_codes(
                ts_codes=tuple(weights), columns=("ts_code", "security_type", "exchange", "curr_type", "name"),
            )
            members = {
                code: name for code, security_type, exchange, currency, name in identities
                if security_type == "EQUITY" and exchange in ("SSE", "SZSE", "BSE") and currency == "CNY"
            }
            daily = self._constituent.read_daily_changes(tuple(members), trade_date=trade_date)
            missing = tuple(code for code in members if daily.get(code) is None)
            suspended = self._constituent.read_suspended(missing, trade_date=trade_date)
        except (IndexWeightLakeSourceError, IndexConstituentLakeSourceError, ReferenceDataReadError) as exc:
            raise IndexDetailQueryError(str(exc)) from exc

        return weight_date, [
            {"con_code": code, "name": name, "weight": weights[code],
             "pct_chg": 0.0 if code in suspended else daily.get(code)}
            for code, name in members.items()
        ]
