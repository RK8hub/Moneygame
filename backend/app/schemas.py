from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class FlagOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    resolution: str
    direction: str
    status: str
    pole_start_ts: int
    pole_end_ts: int
    flag_start_ts: int
    flag_end_ts: int
    breakout_ts: int | None
    pole_height: float
    flag_range: float
    retracement: float
    quality: float
    target: float | None
    stop: float | None


class NewsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    url: str
    source: str
    published_at: int
    summary: str
    sentiment: float


class PredictionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    direction: str
    probability: float
    rationale: str
    components: dict


class CandleOut(BaseModel):
    ts: int
    open: float
    high: float
    low: float
    close: float
    volume: float


class InstrumentSummary(BaseModel):
    epic: str
    name: str
    symbol: str
    kind: str
    currency: str
    last_price: float | None
    change_pct: float | None
    sentiment: float
    flags: list[FlagOut]
    prediction: PredictionOut | None


class InstrumentDetail(InstrumentSummary):
    candles_15m: list[CandleOut]
    candles_daily: list[CandleOut]
    news: list[NewsOut]


class RefreshResult(BaseModel):
    instruments: int
    flags: int
    news: int
    source: str


class AccountOut(BaseModel):
    account_id: str
    account_name: str
    account_type: str
    currency: str
    balance: float
    available: float
    deposit: float
    profit_loss: float
    status: str


class MarketSearchResult(BaseModel):
    epic: str
    symbol: str
    name: str
    kind: str
    market_status: str | None = None
    currency: str | None = None
    bid: float | None = None
    offer: float | None = None
    change_pct: float | None = None
    high: float | None = None
    low: float | None = None


class InstrumentCreate(BaseModel):
    epic: str
