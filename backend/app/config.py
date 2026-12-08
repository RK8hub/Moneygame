from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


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
    flags_lookback: int = 5

    database_url: str = f"sqlite:///{BASE_DIR / 'data' / 'moneygame.db'}"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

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
