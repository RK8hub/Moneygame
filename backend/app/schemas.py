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
    operable: bool | None = None
    skip_reason: str | None = None


class CandlePredictionOut(BaseModel):
    direction: str
    probability: float
    rationale: str
    components: dict = {}


class CandlePredictionHitOut(BaseModel):
    candle_ts: int
    direction: str
    probability: float
    actual_direction: str | None = None
    correct: bool | None = None


class CandlePredictionStatsOut(BaseModel):
    n: int
    hits: int
    hit_rate: float | None = None
    pending: int
    recent: list[CandlePredictionHitOut] = []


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
    candle_prediction: CandlePredictionOut | None = None
    candle_prediction_stats: CandlePredictionStatsOut | None = None


class RefreshResult(BaseModel):
    instruments: int
    flags: int
    news: int
    source: str


class FlagSettingsRequest(BaseModel):
    flags_candles_15m: int = 260
    flags_candles_daily: int = 160
    flags_grace_minutes: int = 60


class FlagSettingsResponse(BaseModel):
    flags_candles_15m: int
    flags_candles_daily: int
    flags_grace_minutes: int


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


# --------------------------------------------------------------------------- #
# Trading
# --------------------------------------------------------------------------- #
class TradeOut(BaseModel):
    id: int
    epic: str
    symbol: str
    direction: str
    mode: str
    resolution: str
    status: str
    size: float
    entry_price: float
    stop: float
    target: float
    opened_at: int
    closed_at: int | None = None
    exit_price: float | None = None
    exit_reason: str | None = None
    pnl: float | None = None
    r_multiple: float | None = None
    p_win: float | None = None
    last_price: float | None = None
    unrealized_pnl: float | None = None


class DecisionOut(BaseModel):
    at: int
    epic: str
    action: str
    reason: str
    resolution: str | None = None


class TradingStatusOut(BaseModel):
    enabled: bool
    mode: str
    paused: bool
    config_error: str | None = None
    warning: str | None = None
    paper_balance: float | None = None
    open_trades: int
    closed_trades: int
    wins: int
    win_rate: float | None = None
    total_pnl: float
    avg_r: float | None = None
    profit_factor: float | None = None
    learner: dict
    learner_resolution: str
    learners: dict
    limits: dict
    cycle: dict


class ResolutionOption(BaseModel):
    key: str
    label: str
    seconds: int


class ResolutionStat(BaseModel):
    resolution: str
    label: str
    seconds: int
    active: bool
    open: int
    closed: int
    wins: int
    win_rate: float | None = None
    avg_r: float | None = None
    total_pnl: float
    profit_factor: float | None = None
    phase: str
    samples: int
    min_trades_to_learn: int
    reliable: bool


class ResolutionConfig(BaseModel):
    main: str
    trading: list[str]
    daily: str
    available: list[ResolutionOption]
    stats: list[ResolutionStat]
    refresh_seconds: int
    refreshing: bool
    min_trades_to_learn: int


class ResolutionUpdate(BaseModel):
    main: str | None = None
    trading: list[str] | None = None
