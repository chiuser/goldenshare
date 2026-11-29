from __future__ import annotations

from datetime import date

import pytest
from pydantic import ValidationError

from src.biz.schemas.wealth.market.index_detail import IndexDetailDataStatusDto
from src.biz.services.wealth.market.index_detail.index_detail_field_mapper import (
    build_quote,
    build_index_kline_bar_fields,
    calculate_amplitude,
    resolve_direction,
)


def _row() -> dict:
    return {
        "trade_date": date(2026, 8, 10),
        "open": 100.0,
        "high": 110.0,
        "low": 90.0,
        "close": 105.0,
        "pre_close": 100.0,
        "change": 5.0,
        "pct_change": 5.0,
        "vol": 1234.0,
        "amount": 5678.0,
    }


def test_index_kline_mapper_uses_frozen_price_and_volume_fields() -> None:
    fields = build_index_kline_bar_fields(_row())

    assert fields["vol"] == 1234.0
    assert fields["volDisplay"] == "0.12万"
    assert fields["changePct"] == 5.0
    assert fields["amplitude"] == 20.0


def test_index_quote_mapper_uses_supplied_volume_for_raw_and_display_contract() -> None:
    quote = build_quote(
        {
            "trade_date": date(2026, 8, 10),
            "close": 105.0,
            "pct_chg": 1.0,
        },
        vol=586_339.0,
        amount=123.0,
    )

    assert quote.vol == 586_339.0
    assert quote.volDisplay == "58.63万"


@pytest.mark.parametrize(
    ("high", "low", "pre_close", "expected"),
    [
        (110.0, 90.0, 100.0, 20.0),
        (None, 90.0, 100.0, None),
        (110.0, None, 100.0, None),
        (110.0, 90.0, None, None),
        (110.0, 90.0, 0.0, None),
    ],
)
def test_calculate_amplitude_preserves_missing_inputs(high, low, pre_close, expected) -> None:
    assert calculate_amplitude(high=high, low=low, pre_close=pre_close) == expected


@pytest.mark.parametrize(
    ("change_pct", "expected"),
    [(1.0, "UP"), (-1.0, "DOWN"), (0.0, "FLAT"), (None, "UNKNOWN")],
)
def test_resolve_direction(change_pct, expected) -> None:
    assert resolve_direction(change_pct) == expected


def test_index_detail_dto_forbids_unfrozen_extra_fields() -> None:
    with pytest.raises(ValidationError):
        IndexDetailDataStatusDto.model_validate(
            {
                "status": "READY",
                "expectedTradeDate": "2026-08-10",
                "observedTradeDate": "2026-08-10",
                "note": "not part of the frozen contract",
            }
        )
