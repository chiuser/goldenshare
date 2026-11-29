from datetime import date
from typing import Any

from src.biz.schemas.wealth.market.index_detail import IndexDailyNineTurnDataStatusDto
from src.biz.schemas.wealth.market.nine_turn import NineTurnMarkerDto
from src.biz.services.wealth.market.nine_turn.nine_turn_response_policy import (
    build_nine_turn_data_status,
    build_nine_turn_marker_from_row,
    validate_index_daily_nine_turn_version,
)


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


def build_index_daily_nine_turn_from_serving(
    *, dates: list[date], rows: dict[date, dict[str, Any]], expected: date,
) -> tuple[list[NineTurnMarkerDto], IndexDailyNineTurnDataStatusDto]:
    markers = []
    observed = None
    matched_count = 0
    for day in dates:
        row = rows.get(day)
        if row is None:
            continue
        validate_index_daily_nine_turn_version(row["formula_version"])
        marker = build_nine_turn_marker_from_row({**row, "nine_turn_matched": True})
        if marker is not None:
            markers.append(marker)
        observed = day
        matched_count += 1
    return markers, build_index_daily_nine_turn_status(
        expected=expected, observed=observed, target_count=len(dates), matched_count=matched_count,
    )
