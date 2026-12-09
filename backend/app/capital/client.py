"""Capital.com data access.

Two interchangeable implementations:

- ``MockCapitalClient``  deterministic synthetic data (default, no credentials).
- ``CapitalClient``      real async client for the Capital.com REST API.

Both return candles in the same normalized shape so the analysis layer never
cares where the data came from.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import random
import time
from datetime import datetime, timezone
from typing import Any

import httpx

from ..config import settings

logger = logging.getLogger("moneygame.capital")

ETF_NAMES = {
    "SPY": "SPDR S&P 500 ETF Trust",
    "QQQ": "Invesco QQQ Trust",
    "VTI": "Vanguard Total Stock Market ETF",
    "ARKK": "ARK Innovation ETF",
    "GLD": "SPDR Gold Shares",
    "IWM": "iShares Russell 2000 ETF",
    "DIA": "SPDR Dow Jones Industrial Average ETF",
    "XLK": "Technology Select Sector SPDR Fund",
    "VOO": "Vanguard S&P 500 ETF",
    "EEM": "iShares MSCI Emerging Markets ETF",
}

RESOLUTION_SECONDS = {
    "MINUTE": 60,
    "MINUTE_5": 300,
    "MINUTE_15": 900,
    "MINUTE_30": 1800,
    "HOUR": 3600,
    "HOUR_4": 14400,
    "DAY": 86400,
    "WEEK": 604800,
}

Candle = dict[str, Any]


class CapitalError(Exception):
    pass


class BaseCapitalClient:
    async def get_active_instruments(self) -> list[dict[str, Any]]:
        raise NotImplementedError

    async def get_candles(self, epic: str, resolution: str, max_bars: int) -> list[Candle]:
        raise NotImplementedError

    async def get_latest_candles(self, epic: str, resolution: str, max_bars: int = 2) -> list[Candle]:
        return await self.get_candles(epic, resolution, max_bars)

    async def get_quotes(self, epics: list[str]) -> dict[str, dict[str, Any]]:
        return {}

    async def ensure_session(self, force: bool = False) -> None:
        return None

    @property
    def session_tokens(self) -> dict[str, str | None]:
        return {"cst": None, "securityToken": None}

    async def get_sentiment(self, epics: list[str]) -> dict[str, float]:
        return {}

    async def get_account_info(self) -> dict[str, Any]:
        raise NotImplementedError

    async def search_markets(self, term: str, limit: int = 10) -> list[dict[str, Any]]:
        raise NotImplementedError

    async def get_market(self, epic: str) -> dict[str, Any] | None:
        raise NotImplementedError

    async def get_dealing_rules(self, epic: str) -> dict[str, float]:
        raise NotImplementedError

    async def list_positions(self) -> list[dict[str, Any]]:
        raise NotImplementedError

    async def open_position(
        self,
        epic: str,
        direction: str,
        size: float,
        stop: float | None = None,
        target: float | None = None,
    ) -> dict[str, Any]:
        raise NotImplementedError

    async def close_position(self, deal_id: str) -> dict[str, Any]:
        raise NotImplementedError

    async def top_up_demo_account(self, amount: float) -> dict[str, Any]:
        raise NotImplementedError

    async def close(self) -> None:
        return None


# --------------------------------------------------------------------------- #
# Deterministic mock implementation
# --------------------------------------------------------------------------- #
def _seed_for(*parts: str) -> int:
    digest = hashlib.sha256(":".join(parts).encode()).hexdigest()
    return int(digest[:12], 16)


def _generate_mock_candles(epic: str, resolution: str, n: int) -> list[Candle]:
    rng = random.Random(_seed_for(epic, resolution))
    interval = RESOLUTION_SECONDS.get(resolution, 900)
    now = int(time.time())
    t = now - (now % interval) - n * interval
    price = 80.0 + (_seed_for(epic) % 420)
    direction = 1 if _seed_for(epic) % 2 == 0 else -1
    candles: list[Candle] = []

    def emit(o: float, h: float, l: float, c: float, v: float) -> None:
        candles.append(
            {
                "ts": t,
                "open": round(o, 4),
                "high": round(h, 4),
                "low": round(l, 4),
                "close": round(c, 4),
                "volume": round(v, 2),
            }
        )

    while len(candles) < n:
        # Occasional noise so the series is not perfectly periodic.
        if rng.random() < 0.12:
            for _ in range(rng.randint(2, 5)):
                if len(candles) >= n:
                    break
                o = price
                c = o * (1 + rng.uniform(-0.006, 0.006))
                h = max(o, c) * (1 + rng.uniform(0.0, 0.003))
                l = min(o, c) * (1 - rng.uniform(0.0, 0.003))
                emit(o, h, l, c, rng.uniform(4e5, 9e5))
                price = c
                t += interval
            if rng.random() < 0.5:
                direction *= -1
            continue

        # Pole: strong, consistent directional move.
        pole_len = rng.randint(5, 8)
        pole_start = price
        bar = price * rng.uniform(0.010, 0.016)
        for _ in range(pole_len):
            if len(candles) >= n:
                break
            o = price
            c = o + direction * bar * rng.uniform(0.85, 1.15)
            h = max(o, c) + abs(bar) * rng.uniform(0.05, 0.20)
            l = min(o, c) - abs(bar) * rng.uniform(0.05, 0.20)
            emit(o, h, l, c, rng.uniform(1.0e6, 2.0e6))
            price = c
            t += interval
        pole_height = abs(price - pole_start) or price * 0.05

        # Flag: tight consolidation with a shallow retracement and low volume.
        flag_len = rng.randint(6, 12)
        for _ in range(flag_len):
            if len(candles) >= n:
                break
            o = price
            drift = -direction * pole_height * rng.uniform(0.012, 0.030)
            c = o + drift + rng.uniform(-1, 1) * pole_height * 0.030
            h = max(o, c) + pole_height * rng.uniform(0.010, 0.040)
            l = min(o, c) - pole_height * rng.uniform(0.010, 0.040)
            emit(o, h, l, c, rng.uniform(3.0e5, 7.0e5))
            price = c
            t += interval

        # Breakout, sometimes omitted so a "forming" flag remains at the end.
        if rng.random() >= 0.3:
            for _ in range(rng.randint(1, 3)):
                if len(candles) >= n:
                    break
                o = price
                c = o + direction * pole_height * rng.uniform(0.22, 0.40)
                h = max(o, c) + pole_height * rng.uniform(0.02, 0.06)
                l = min(o, c) - pole_height * rng.uniform(0.01, 0.03)
                emit(o, h, l, c, rng.uniform(1.4e6, 2.8e6))
                price = c
                t += interval

        if rng.random() < 0.7:
            direction *= -1

    return candles[:n]


MOCK_MARKETS = [
    {"epic": "AAPL", "symbol": "AAPL", "name": "Apple Inc", "kind": "SHARE", "market_status": "TRADEABLE", "currency": "USD"},
    {"epic": "TSLA", "symbol": "TSLA", "name": "Tesla Inc", "kind": "SHARE", "market_status": "TRADEABLE", "currency": "USD"},
    {"epic": "MSFT", "symbol": "MSFT", "name": "Microsoft Corp", "kind": "SHARE", "market_status": "TRADEABLE", "currency": "USD"},
    {"epic": "NVDA", "symbol": "NVDA", "name": "NVIDIA Corp", "kind": "SHARE", "market_status": "TRADEABLE", "currency": "USD"},
    {"epic": "AMZN", "symbol": "AMZN", "name": "Amazon.com Inc", "kind": "SHARE", "market_status": "TRADEABLE", "currency": "USD"},
    {"epic": "GOOGL", "symbol": "GOOGL", "name": "Alphabet Inc", "kind": "SHARE", "market_status": "TRADEABLE", "currency": "USD"},
    {"epic": "META", "symbol": "META", "name": "Meta Platforms", "kind": "SHARE", "market_status": "TRADEABLE", "currency": "USD"},
    {"epic": "SPY", "symbol": "SPY", "name": "SPDR S&P 500 ETF", "kind": "ETF", "market_status": "TRADEABLE", "currency": "USD"},
    {"epic": "QQQ", "symbol": "QQQ", "name": "Invesco QQQ Trust", "kind": "ETF", "market_status": "TRADEABLE", "currency": "USD"},
    {"epic": "GLD", "symbol": "GLD", "name": "SPDR Gold Shares", "kind": "ETF", "market_status": "TRADEABLE", "currency": "USD"},
    {"epic": "GOLD", "symbol": "GOLD", "name": "Gold", "kind": "COMMODITY", "market_status": "TRADEABLE", "currency": "USD"},
    {"epic": "BTCUSD", "symbol": "BTCUSD", "name": "Bitcoin/USD", "kind": "CRYPTO", "market_status": "TRADEABLE", "currency": "USD"},
    {"epic": "EURUSD", "symbol": "EURUSD", "name": "EUR/USD", "kind": "CURRENCY", "market_status": "TRADEABLE", "currency": "USD"},
    {"epic": "US30", "symbol": "US30", "name": "US Wall Street 30", "kind": "INDEX", "market_status": "TRADEABLE", "currency": "USD"},
]


def _mock_quote(epic: str) -> dict[str, Any]:
    seed = _seed_for(epic, "quote")
    base = 20.0 + (seed % 5000) / 10.0
    change_pct = round(((seed % 1000) - 500) / 100.0, 2)
    spread = max(0.01, base * 0.0005)
    bid = round(base - spread, 4)
    offer = round(base + spread, 4)
    high = round(max(bid, offer) * 1.01, 4)
    low = round(min(bid, offer) * 0.99, 4)
    return {"bid": bid, "offer": offer, "change_pct": change_pct, "high": high, "low": low}


class MockCapitalClient(BaseCapitalClient):
    async def get_active_instruments(self) -> list[dict[str, Any]]:
        return [
            {
                "epic": epic,
                "name": ETF_NAMES.get(epic, f"{epic} ETF"),
                "symbol": epic,
                "kind": "ETF",
                "currency": "USD",
            }
            for epic in settings.universe_list
        ]

    async def get_candles(self, epic: str, resolution: str, max_bars: int) -> list[Candle]:
        return _generate_mock_candles(epic, resolution, max_bars)

    async def get_quotes(self, epics: list[str]) -> dict[str, dict[str, Any]]:
        quotes: dict[str, dict[str, Any]] = {}
        for epic in epics:
            market = await self.get_market(epic)
            if market is not None:
                quotes[epic] = market
        return quotes

    async def get_sentiment(self, epics: list[str]) -> dict[str, float]:
        out: dict[str, float] = {}
        for epic in epics:
            seed = _seed_for(epic, "sentiment")
            out[epic] = round((seed % 2001 - 1000) / 1000.0, 4)
        return out

    async def get_account_info(self) -> dict[str, Any]:
        return {
            "account_id": "MOCK",
            "account_name": "Demo",
            "account_type": "CFD",
            "currency": "USD",
            "balance": 10000.0,
            "available": 10000.0,
            "deposit": 10000.0,
            "profit_loss": 0.0,
            "status": "OPEN",
        }

    async def search_markets(self, term: str, limit: int = 10) -> list[dict[str, Any]]:
        term_l = term.strip().lower()
        results: list[dict[str, Any]] = []
        for item in MOCK_MARKETS:
            hay = f"{item['name']} {item['symbol']} {item['epic']}".lower()
            if term_l in hay:
                results.append({**item, **_mock_quote(item["epic"])})
        return results[:limit]

    async def get_market(self, epic: str) -> dict[str, Any] | None:
        epic_u = epic.strip().upper()
        for item in MOCK_MARKETS:
            if item["epic"].upper() == epic_u:
                return {**item, **_mock_quote(item["epic"])}
        return {
            "epic": epic_u,
            "symbol": epic_u,
            "name": epic_u,
            "kind": "INSTRUMENT",
            "currency": "USD",
            "market_status": "TRADEABLE",
            **_mock_quote(epic_u),
        }


# --------------------------------------------------------------------------- #
# Real Capital.com implementation
# --------------------------------------------------------------------------- #
def _parse_ts(value: str | None) -> int:
    if not value:
        return int(time.time())
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp())
    except ValueError:
        return int(time.time())


def _price(price_dict: dict[str, Any] | None) -> float:
    if not price_dict:
        return 0.0
    for key in ("bid", "lastTraded", "ask"):
        if price_dict.get(key) is not None:
            return float(price_dict[key])
    return 0.0


def _as_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


class CapitalClient(BaseCapitalClient):
    # Limitador compartido entre instancias: evita ráfagas 429 (demo sensible).
    _rate_lock: asyncio.Lock | None = None
    _next_request_at: float = 0.0
    _min_interval: float = 0.15  # s entre requests REST (suave; evita bursts)

    def __init__(self) -> None:
        self.base_url = settings.capital_base_url.rstrip("/")
        self.api_key = settings.capital_api_key
        self.identifier = settings.capital_identifier
        self.password = settings.capital_api_key_password
        self.cst: str | None = None
        self.security_token: str | None = None
        self.account_id: str | None = None
        self.last_auth_at: float = 0.0
        self._http = httpx.AsyncClient(timeout=settings.capital_timeout_seconds)

    def _headers(self) -> dict[str, str]:
        headers = {"X-CAP-API-KEY": self.api_key, "Content-Type": "application/json"}
        if self.cst:
            headers["CST"] = self.cst
        if self.security_token:
            headers["X-SECURITY-TOKEN"] = self.security_token
        return headers

    @staticmethod
    def _retry_wait(response: httpx.Response, attempt: int) -> float:
        try:
            wait = float(response.headers.get("Retry-After", "") or 0)
        except ValueError:
            wait = 0.0
        if wait <= 0:
            wait = float(2 * (attempt + 1))
        return min(max(wait, 1.0), 30.0)

    def _get_rate_lock(self) -> asyncio.Lock:
        lock = type(self)._rate_lock
        if lock is None:
            lock = asyncio.Lock()
            type(self)._rate_lock = lock
        return lock

    async def _throttle(self) -> None:
        lock = self._get_rate_lock()
        async with lock:
            now = time.monotonic()
            wait = type(self)._next_request_at - now
            if wait > 0:
                await asyncio.sleep(wait)
            now = time.monotonic()
            type(self)._next_request_at = max(type(self)._next_request_at, now) + type(self)._min_interval

    async def _backoff(self, seconds: float) -> None:
        lock = self._get_rate_lock()
        async with lock:
            type(self)._next_request_at = max(type(self)._next_request_at, time.monotonic() + seconds)

    async def _authenticate(self) -> None:
        if not (self.api_key and self.identifier and self.password):
            raise CapitalError(
                "Faltan credenciales de Capital.com (CAPITAL_API_KEY, "
                "CAPITAL_IDENTIFIER, CAPITAL_API_KEY_PASSWORD)"
            )
        last: httpx.Response | None = None
        for attempt in range(4):
            await self._throttle()
            last = await self._http.post(
                f"{self.base_url}/api/v1/session",
                headers={"X-CAP-API-KEY": self.api_key, "Content-Type": "application/json"},
                json={"identifier": self.identifier, "password": self.password},
            )
            if last.status_code == 200:
                self.cst = last.headers.get("CST")
                self.security_token = last.headers.get("X-SECURITY-TOKEN")
                self.last_auth_at = time.time()
                return
            if last.status_code != 429:
                break
            wait = self._retry_wait(last, attempt)
            logger.warning("Capital.com auth 429; reintento %s/4 en %.1fs", attempt + 1, wait)
            await self._backoff(wait)
        assert last is not None
        raise CapitalError(
            f"Autenticacion fallida ({last.status_code}): {last.text[:200]}"
        )

    async def ensure_session(self, force: bool = False) -> None:
        if force or not self.cst or not self.security_token:
            await self._authenticate()

    @property
    def session_tokens(self) -> dict[str, str | None]:
        return {"cst": self.cst, "securityToken": self.security_token}

    async def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        if not self.cst:
            await self._authenticate()

        url = f"{self.base_url}{path}"
        response: httpx.Response | None = None
        for attempt in range(4):
            await self._throttle()
            response = await self._http.request(method, url, headers=self._headers(), **kwargs)
            if response.status_code == 401:
                await self._authenticate()
                continue
            if response.status_code == 429 and attempt < 3:
                wait = self._retry_wait(response, attempt)
                logger.warning("%s %s -> 429; reintento %s/4 en %.1fs", method, path, attempt + 1, wait)
                await self._backoff(wait)
                continue
            break

        assert response is not None
        if response.status_code >= 400:
            raise CapitalError(f"{method} {path} -> {response.status_code}: {response.text[:200]}")
        return response.json()

    @staticmethod
    def _parse_market_details(details: list[dict[str, Any]]) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        for item in details:
            instrument = item.get("instrument", {}) or {}
            snapshot = item.get("snapshot", {}) or item.get("dealingRules", {}) or {}
            epic = instrument.get("epic") or item.get("epic")
            if not epic:
                continue
            results.append(
                {
                    "epic": epic,
                    "name": instrument.get("name") or ETF_NAMES.get(epic, epic),
                    "symbol": instrument.get("symbol") or epic,
                    "kind": instrument.get("type", "ETF"),
                    "currency": instrument.get("currency", "USD"),
                    "market_status": (snapshot.get("marketStatus") or item.get("marketStatus")),
                    "bid": _as_float(snapshot.get("bid") or item.get("bid")),
                    "offer": _as_float(snapshot.get("offer") or item.get("offer")),
                    "change_pct": _as_float(snapshot.get("percentageChange") or item.get("percentageChange")),
                    "high": _as_float(snapshot.get("high") or item.get("high")),
                    "low": _as_float(snapshot.get("low") or item.get("low")),
                }
            )
        return results

    @staticmethod
    def _parse_markets_flat(markets: list[dict[str, Any]]) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        for item in markets:
            epic = item.get("epic")
            if not epic:
                continue
            results.append(
                {
                    "epic": epic,
                    "name": item.get("instrumentName") or ETF_NAMES.get(epic, epic),
                    "symbol": item.get("symbol") or epic,
                    "kind": item.get("instrumentType") or "INSTRUMENT",
                    "currency": item.get("currency"),
                    "market_status": item.get("marketStatus"),
                    "bid": _as_float(item.get("bid")),
                    "offer": _as_float(item.get("offer")),
                    "change_pct": _as_float(item.get("percentageChange")),
                    "high": _as_float(item.get("high")),
                    "low": _as_float(item.get("low")),
                }
            )
        return results

    async def _search_market(self, term: str) -> list[dict[str, Any]]:
        return await self.search_markets(term, limit=settings.search_limit)

    async def get_account_info(self) -> dict[str, Any]:
        data = await self._request("GET", "/api/v1/accounts")
        accounts = data.get("accounts") or []
        if not accounts:
            raise CapitalError("Capital.com no devolvio cuentas")
        account = next((a for a in accounts if a.get("preferred")), accounts[0])
        balance = account.get("balance") or {}
        return {
            "account_id": str(account.get("accountId") or ""),
            "account_name": str(account.get("accountName") or ""),
            "account_type": str(account.get("accountType") or ""),
            "currency": str(account.get("currency") or ""),
            "balance": float(balance.get("balance") or 0.0),
            "available": float(balance.get("available") or 0.0),
            "deposit": float(balance.get("deposit") or 0.0),
            "profit_loss": float(balance.get("profitLoss") or 0.0),
            "status": str(account.get("status") or ""),
        }

    async def search_markets(self, term: str, limit: int = 10) -> list[dict[str, Any]]:
        data = await self._request("GET", "/api/v1/markets", params={"searchTerm": term})
        markets = data.get("markets")
        if isinstance(markets, list):
            results = self._parse_markets_flat(markets)
        else:
            results = self._parse_market_details(data.get("marketDetails") or [])
        return results[: max(0, int(limit))]

    async def get_market(self, epic: str) -> dict[str, Any] | None:
        data = await self._request("GET", "/api/v1/markets", params={"epics": epic})
        details = data.get("marketDetails") or []
        results = self._parse_market_details(details)
        if results:
            for item in results:
                if str(item.get("epic", "")).upper() == epic.upper():
                    return item
            return results[0]
        markets = data.get("markets") or []
        flat = self._parse_markets_flat(markets)
        for item in flat:
            if str(item.get("epic", "")).upper() == epic.upper():
                return item
        return flat[0] if flat else None

    async def get_active_instruments(self) -> list[dict[str, Any]]:
        epics = settings.universe_list
        if not epics:
            positions = await self._request("GET", "/api/v1/positions")
            epics = sorted(
                {
                    p.get("market", {}).get("epic")
                    for p in positions.get("positions", [])
                    if p.get("market", {}).get("epic")
                }
            )
        if not epics:
            return []

        data = await self._request(
            "GET", "/api/v1/markets", params={"epics": ",".join(epics[:50])}
        )
        details = data.get("marketDetails") or data.get("markets") or []
        results = self._parse_market_details(details)
        if results:
            return results

        # Configured symbols may not be valid Capital.com epics; search them.
        logger.info("Epics %s no resueltos; buscando por simbolo", epics)
        seen: set[str] = set()
        for term in epics:
            try:
                found = await self._search_market(term)
            except CapitalError as exc:
                logger.warning("Busqueda '%s' fallo: %s", term, exc)
                continue
            exact = [
                item
                for item in found
                if item["symbol"].upper() == term.upper()
                or item["epic"].upper() == term.upper()
            ]
            for item in exact[:1]:
                if item["epic"] not in seen:
                    seen.add(item["epic"])
                    results.append(item)
        return results

    async def get_quotes(self, epics: list[str]) -> dict[str, dict[str, Any]]:
        if not epics:
            return {}
        data = await self._request(
            "GET", "/api/v1/markets", params={"epics": ",".join(epics)}
        )
        details = data.get("marketDetails") or []
        parsed = self._parse_market_details(details)
        if not parsed:
            parsed = self._parse_markets_flat(data.get("markets") or [])
        return {item["epic"]: item for item in parsed if item.get("epic")}

    async def get_candles(self, epic: str, resolution: str, max_bars: int) -> list[Candle]:
        data = await self._request(
            "GET",
            f"/api/v1/prices/{epic}",
            params={"resolution": resolution, "max": max_bars},
        )
        candles: list[Candle] = []
        for p in data.get("prices", []):
            candles.append(
                {
                    "ts": _parse_ts(p.get("snapshotTimeUTC") or p.get("snapshotTime")),
                    "open": _price(p.get("openPrice")),
                    "high": _price(p.get("highPrice")),
                    "low": _price(p.get("lowPrice")),
                    "close": _price(p.get("closePrice")),
                    "volume": float(p.get("lastTradedVolume") or 0.0),
                }
            )
        return candles

    async def get_sentiment(self, epics: list[str]) -> dict[str, float]:
        if not epics:
            return {}
        data = await self._request(
            "GET", "/api/v1/clientsentiment", params={"marketIds": ",".join(epics)}
        )
        out: dict[str, float] = {}
        for item in data.get("clientSentiments", []):
            market_id = item.get("marketId")
            long_pct = float(item.get("longPositionPercentage", 0) or 0)
            short_pct = float(item.get("shortPositionPercentage", 0) or 0)
            total = long_pct + short_pct
            if market_id and total:
                out[market_id] = round((long_pct - short_pct) / total, 4)
        return out

    async def get_dealing_rules(self, epic: str) -> dict[str, float]:
        """Tamaño mínimo y paso de la posición según las reglas del mercado."""
        min_size = 0.1
        step = 0.1
        try:
            data = await self._request("GET", f"/api/v1/markets/{epic}")
            rules = data.get("dealingRules") or {}
            min_rule = rules.get("minDealSize") or {}
            value = _as_float(min_rule.get("value"))
            if value and value > 0:
                min_size = value
                step = value
        except CapitalError:
            pass
        return {"min_size": min_size, "step": step}

    async def list_positions(self) -> list[dict[str, Any]]:
        """Posiciones abiertas en la cuenta (normalizadas para el motor)."""
        data = await self._request("GET", "/api/v1/positions")
        out: list[dict[str, Any]] = []
        for item in data.get("positions") or []:
            position = item.get("position") or {}
            market = item.get("market") or {}
            deal_id = position.get("dealId")
            if not deal_id:
                continue
            direction_raw = str(position.get("direction") or "").upper()
            out.append(
                {
                    "deal_id": str(deal_id),
                    "deal_reference": position.get("dealReference"),
                    "epic": market.get("epic"),
                    "symbol": market.get("instrumentName") or market.get("epic"),
                    "direction": "buy" if direction_raw == "BUY" else "sell",
                    "size": _as_float(position.get("size")) or 0.0,
                    "level": _as_float(position.get("level")),
                    "stop": _as_float(position.get("stopLevel")),
                    "target": _as_float(position.get("profitLevel")),
                    "upl": _as_float(position.get("upl")),
                    "currency": position.get("currency") or market.get("currency"),
                    "created_at": _parse_ts(
                        position.get("createdDateUTC") or position.get("createdDate")
                    ),
                }
            )
        return out

    async def confirm_deal(self, deal_reference: str, attempts: int = 5) -> dict[str, Any]:
        """Capital confirma una orden de forma asíncrona vía dealReference."""
        last: dict[str, Any] = {}
        for attempt in range(attempts):
            try:
                last = await self._request("GET", f"/api/v1/confirms/{deal_reference}")
            except CapitalError:
                if attempt == attempts - 1:
                    raise
                await asyncio.sleep(0.4 * (attempt + 1))
                continue
            status = str(last.get("dealStatus") or "").upper()
            if status and status != "PENDING":
                break
            await asyncio.sleep(0.4 * (attempt + 1))
        status = str(last.get("dealStatus") or "").upper()
        if status and status != "ACCEPTED":
            reason = last.get("reason") or last.get("dealStatus") or "rechazada"
            raise CapitalError(f"Orden no aceptada: {reason}")
        return last

    async def open_position(
        self,
        epic: str,
        direction: str,
        size: float,
        stop: float | None = None,
        target: float | None = None,
    ) -> dict[str, Any]:
        """Abre una posición a mercado con stop y objetivo (si se indican)."""
        started = time.time()
        body: dict[str, Any] = {
            "epic": epic,
            "direction": "BUY" if direction.lower() == "buy" else "SELL",
            "size": size,
            "orderType": "MARKET",
            "guaranteedStop": False,
            "forceOpen": True,
        }
        if stop is not None:
            body["stopLevel"] = round(float(stop), 6)
        if target is not None:
            body["profitLevel"] = round(float(target), 6)
        created = await self._request("POST", "/api/v1/positions", json=body)
        reference = created.get("dealReference")
        if not reference:
            raise CapitalError("Capital.com no devolvió dealReference al abrir")
        confirm = await self.confirm_deal(reference)
        order_deal_id = confirm.get("dealId") or created.get("dealId")
        # El dealId de la confirmación es el de la orden; para cerrar hay que usar
        # el dealId de la POSICIÓN (GET /positions). Lo resolvemos listando.
        deal_id = str(order_deal_id) if order_deal_id else None
        try:
            want = "buy" if direction.lower() == "buy" else "sell"
            positions = await self.list_positions()
            matches = [
                p
                for p in positions
                if str(p.get("epic") or "").upper() == epic.upper()
                and p.get("direction") == want
            ]
            recent = [p for p in matches if (p.get("created_at") or 0) >= started - 10]
            pool = recent or matches
            if pool:
                best = max(pool, key=lambda p: p.get("created_at") or 0)
                deal_id = str(best["deal_id"])
        except CapitalError:
            pass
        if not deal_id:
            raise CapitalError("Capital.com no devolvió dealId tras confirmar")
        return {
            "deal_id": deal_id,
            "deal_reference": reference,
            "level": _as_float(confirm.get("level")),
            "size": _as_float(confirm.get("size")) or size,
            "stop": _as_float(confirm.get("stopLevel")),
            "target": _as_float(confirm.get("profitLevel")),
        }

    async def close_position(self, deal_id: str) -> dict[str, Any]:
        """Cierra por completo una posición abierta y confirma la operación."""
        created = await self._request("DELETE", f"/api/v1/positions/{deal_id}")
        reference = created.get("dealReference")
        if not reference:
            return {"deal_id": deal_id, "closed": True}
        confirm = await self.confirm_deal(reference)
        return {"deal_id": deal_id, "deal_reference": reference, "confirm": confirm}

    async def top_up_demo_account(self, amount: float) -> dict[str, Any]:
        """Añade fondos ficticios a la cuenta DEMO (endpoint oficial topUp)."""
        if "demo" not in self.base_url.lower():
            raise CapitalError("topUp solo está permitido en el endpoint DEMO de Capital.com")
        amount = round(float(amount), 2)
        if amount <= 0:
            raise CapitalError("El importe debe ser mayor que 0")
        if amount > 100000:
            raise CapitalError("El importe máximo permitido por Capital.com es 100000")
        data = await self._request("POST", "/api/v1/accounts/topUp", json={"amount": amount})
        return {"amount": amount, "result": data}

    async def close(self) -> None:
        await self._http.aclose()


def get_capital_client() -> BaseCapitalClient:
    if settings.data_source.lower() == "capital":
        missing = [
            name
            for name, value in (
                ("CAPITAL_API_KEY", settings.capital_api_key),
                ("CAPITAL_IDENTIFIER", settings.capital_identifier),
                ("CAPITAL_API_KEY_PASSWORD", settings.capital_api_key_password),
            )
            if not value
        ]
        if missing:
            raise CapitalError(
                "DATA_SOURCE=capital requiere credenciales: " + ", ".join(missing)
            )
        return CapitalClient()
    return MockCapitalClient()
