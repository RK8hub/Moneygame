from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent

# Resoluciones que se pueden elegir para analizar y operar.
RESOLUTIONS: dict[str, str] = {
    "MINUTE": "1m",
    "MINUTE_5": "5m",
    "MINUTE_15": "15m",
    "MINUTE_30": "30m",
    "HOUR": "1h",
    "HOUR_4": "4h",
    "DAY": "1d",
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Data source: "mock" (deterministic synthetic data) or "capital" (real API)
    data_source: str = "mock"

    # Capital.com credentials (demo recommended)
    capital_base_url: str = "https://demo-api-capital.backend-capital.com"
    capital_api_key: str = ""
    capital_identifier: str = ""
    capital_api_key_password: str = ""
    capital_streaming_url: str = ""

    # Legacy: only used by get_active_instruments (watchlist is dynamic).
    universe: str = ""

    capital_timeout_seconds: float = 30.0
    search_limit: int = 10
    max_watchlist: int = 25

    # News provider: "mock" (deterministic) or "rss" (Google News RSS)
    news_provider: str = "mock"

    # Automatic refresh (background task)
    auto_refresh: bool = True
    refresh_interval_seconds: int = 300
    startup_refresh: bool = True

    # Live updates (WebSocket with REST fallback)
    live_enabled: bool = True
    live_source: str = "auto"  # auto | stream | poll
    live_price_type: str = "bid"
    live_push_seconds: float = 0.5
    live_analysis_seconds: float = 1.0
    live_persist_seconds: int = 15
    live_reconcile_seconds: int = 30
    live_heartbeat_seconds: int = 240
    live_reconnect_max_seconds: int = 60
    live_focus_grace_seconds: int = 30
    live_poll_seconds: float = 5.0

    # Analysis parameters
    flags_resolution: str = "MINUTE_15"
    daily_resolution: str = "DAY"
    candles_15m: int = 260
    candles_daily: int = 160
    flags_candles_15m: int = 260
    flags_candles_daily: int = 160
    flags_lookback: int = 5
    flags_grace_minutes: int = 60

    # Resoluciones en las que opera el bot (lista separada por comas).
    # Vacío = solo la resolución principal (FLAGS_RESOLUTION).
    trade_resolutions: str = ""

    # --- Trading (bot que compra y vende) -------------------------------
    trading_enabled: bool = False
    trading_mode: str = "paper"
    # Cada cuánto el bot revisa el mercado mientras la UI supervisa (segundos).
    trading_interval_seconds: int = 30
    risk_per_trade_pct: float = 1.0
    max_open_trades: int = 3
    max_daily_loss_pct: float = 3.0
    max_notional_pct: float = 100.0
    min_flag_quality: float = 0.5
    min_reward_risk: float = 1.2
    signal_max_age_bars: int = 3
    max_hold_bars: int = 96
    paper_start_balance: float = 10000.0
    paper_cost_pct: float = 0.03
    min_trades_to_learn: int = 20
    min_expected_r: float = 0.05
    explore_rate: float = 0.10

    database_url: str = f"sqlite:///{BASE_DIR / 'data' / 'moneygame.db'}"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    @property
    def trade_resolution_list(self) -> list[str]:
        items = [x.strip().upper() for x in self.trade_resolutions.split(",") if x.strip()]
        items = [x for x in dict.fromkeys(items) if x in RESOLUTIONS]
        return items or [self.flags_resolution]

    @property
    def universe_list(self) -> list[str]:
        return [item.strip().upper() for item in self.universe.split(",") if item.strip()]

    @property
    def capital_streaming_url_resolved(self) -> str:
        if self.capital_streaming_url:
            return self.capital_streaming_url
        return "wss://api-streaming-capital.backend-capital.com/connect"

    @property
    def capital_credentials_complete(self) -> bool:
        return all(
            (
                self.capital_api_key,
                self.capital_identifier,
                self.capital_api_key_password,
            )
        )

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]


settings = Settings()
