from __future__ import annotations

from datetime import date

from src.biz.schemas.wealth.market.major_indices_intraday import (
    MajorIndexIntradayRowDto,
    MajorIndicesIntradayResponseDto,
)
from src.biz.services.wealth.config.strategy_config_models import (
    MajorIndicesStrategyPayload,
    StrategyConfigValidationError,
)
from src.biz.services.wealth.config.strategy_config_service import StrategyConfigService
from src.foundation.clients.local_lake.major_index_mins_contract import MAJOR_INDEX_MINS_GOLD_CODES
from src.foundation.clients.local_lake.major_index_mins_reader import MajorIndexMinsLakeReader


def query_major_indices_intraday(
    reader: MajorIndexMinsLakeReader, *, trade_date: date
) -> MajorIndicesIntradayResponseDto:
    payload = StrategyConfigService().get_payload(module_key="majorIndices", market="CN_A")
    if not isinstance(payload, MajorIndicesStrategyPayload):
        raise StrategyConfigValidationError("majorIndices payload model mismatch")

    codes = [code for code in payload.index_codes if code in MAJOR_INDEX_MINS_GOLD_CODES]
    closes = reader.read_intraday_closes(trade_date=trade_date, ts_codes=codes)
    rows = [MajorIndexIntradayRowDto(tsCode=code, closes=closes[code]) for code in codes] if closes else []
    return MajorIndicesIntradayResponseDto(tradeDate=trade_date, rows=rows)
