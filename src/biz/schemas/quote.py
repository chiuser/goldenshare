from __future__ import annotations

from datetime import date

from pydantic import BaseModel


class QuoteRelatedInfoItem(BaseModel):
    type: str
    title: str
    value: str
    action_target: str | None = None


class QuoteRelatedInfoCapability(BaseModel):
    related_etf: str | None = None


class QuoteRelatedInfoResponse(BaseModel):
    items: list[QuoteRelatedInfoItem]
    capability: QuoteRelatedInfoCapability | None = None


class QuoteAnnouncementsCapability(BaseModel):
    status: str
    reason: str


class QuoteAnnouncementItem(BaseModel):
    id: str
    title: str
    ann_date: date
    category: str | None = None
    source: str | None = None


class QuoteAnnouncementsResponse(BaseModel):
    items: list[QuoteAnnouncementItem]
    capability: QuoteAnnouncementsCapability


class MarketTradeCalendarItem(BaseModel):
    trade_date: date
    is_open: bool
    pretrade_date: date | None = None


class MarketTradeCalendarResponse(BaseModel):
    exchange: str
    items: list[MarketTradeCalendarItem]
