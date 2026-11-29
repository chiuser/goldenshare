from datetime import date

from src.biz.schemas.wealth.market.index_detail import IndexDailyNineTurnDataStatusDto
from src.biz.services.wealth.market.nine_turn.nine_turn_response_policy import build_nine_turn_data_status


def build_index_daily_nine_turn_status(
    *, expected: date, observed: date | None, target_count: int, matched_count: int,
) -> IndexDailyNineTurnDataStatusDto:
    status = build_nine_turn_data_status(
        source_row_count=target_count,
        matched_row_count=matched_count,
        missing_row_count=target_count - matched_count,
        expected_end_date=expected,
        observed_end_date=observed,
    )
    return IndexDailyNineTurnDataStatusDto(**status.model_dump())
