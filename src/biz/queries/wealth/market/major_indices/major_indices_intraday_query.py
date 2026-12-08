from __future__ import annotations

import logging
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
from src.foundation.clients.local_lake.index_daily_reader import IndexDailyLakeReader, IndexDailyLakeSourceError
from src.foundation.clients.local_lake.major_index_mins_contract import MAJOR_INDEX_MINS_GOLD_CODES
from src.foundation.clients.local_lake.major_index_mins_reader import MajorIndexMinsLakeReader


logger = logging.getLogger(__name__)


def query_major_indices_intraday(
    reader: MajorIndexMinsLakeReader, daily_reader: IndexDailyLakeReader, *, trade_date: date
) -> MajorIndicesIntradayResponseDto:
    payload = StrategyConfigService().get_payload(module_key="majorIndices", market="CN_A")
    if not isinstance(payload, MajorIndicesStrategyPayload):
        raise StrategyConfigValidationError("majorIndices payload model mismatch")

    codes = [code for code in payload.index_codes if code in MAJOR_INDEX_MINS_GOLD_CODES]
    closes = reader.read_intraday_closes(trade_date=trade_date, ts_codes=codes)
    if not closes:
        return MajorIndicesIntradayResponseDto(tradeDate=trade_date, rows=[])

    previous_closes: dict[str, float] = {}
    try:
        calendar = daily_reader.calendar_rows(end=trade_date)
        previous_day = calendar[0][2] if calendar else None
        if previous_day is not None:
            previous_closes = daily_reader.daily_closes(trade_date=previous_day, ts_codes=codes)
    except IndexDailyLakeSourceError as exc:
        logger.warning("主要指数昨收读取失败，分时交易日 %s：%s", trade_date, exc)

    rows = [
        MajorIndexIntradayRowDto(tsCode=code, closes=closes[code], preClose=previous_closes.get(code))
        for code in codes
    ]
    return MajorIndicesIntradayResponseDto(tradeDate=trade_date, rows=rows)
