"""Real-time market data engine.

The engine keeps the focused instrument in memory, merges Capital.com WebSocket
quotes/OHLC frames (or REST polling fallback), recomputes flags + prediction at a
controlled rate, broadcasts updates to WebSocket listeners and persists a
throttled snapshot to SQLite.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import random
import time
from dataclasses import dataclass, field
from typing import Any

from .analysis.flags import detect_flags
from .analysis.feedback import evaluate_pending_predictions, recalibrate
from .analysis.predictor import predict_next_flag
from .capital.client import (
    RESOLUTION_SECONDS,
    BaseCapitalClient,
    get_capital_client,
)
from .capital.stream import CapitalStreamFeed
from .config import settings
from .db import Candle, Flag, Instrument, NewsItem, Prediction, SessionLocal, Session
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from .services import get_instrument_detail

logger = logging.getLogger("moneygame.live")


def _live_flag_id(flag: dict[str, Any]) -> int:
    payload = "|".join(
        str(flag.get(key))
        for key in (
            "resolution",
            "direction",
            "pole_start_ts",
            "pole_end_ts",
            "flag_end_ts",
        )
    )
    digest = hashlib.sha1(payload.encode()).hexdigest()
    return -int(digest[:8], 16)


def _flag_signature(flags: list[dict[str, Any]]) -> tuple:
    return tuple(
        (
            flag.get("resolution"),
            flag.get("direction"),
            flag.get("status"),
            flag.get("pole_start_ts"),
            flag.get("flag_end_ts"),
            round(float(flag.get("quality", 0.0)), 4),
        )
        for flag in flags
    )


def _merge_candle(candles: list[dict[str, Any]], candle: dict[str, Any], max_bars: int) -> bool:
    """Merge one OHLC frame into a series. Returns True when it changed."""
    if not candles:
        candles.append(candle)
        return True

    last = candles[-1]
    if candle["ts"] == last["ts"]:
        merged = {**last, **candle}
        if not candle.get("volume"):
            merged["volume"] = last.get("volume", 0.0)
        candles[-1] = merged
        return True
    if candle["ts"] > last["ts"]:
        candles.append(candle)
        if len(candles) > max_bars:
            del candles[: len(candles) - max_bars]
        return True

    for index in range(len(candles) - 1, -1, -1):
        if candles[index]["ts"] == candle["ts"]:
            merged = {**candles[index], **candle}
            if not candle.get("volume"):
                merged["volume"] = candles[index].get("volume", 0.0)
            candles[index] = merged
            return True
    return False


def _series(candles: list[dict[str, Any]], max_bars: int) -> list[dict[str, Any]]:
    seen: dict[int, dict[str, Any]] = {}
    for candle in candles:
        seen[int(candle["ts"])] = candle
    ordered = [seen[ts] for ts in sorted(seen)]
    return ordered[-max_bars:]


def _merge_quote(
    candles: list[dict[str, Any]],
    price: float,
    resolution: str,
    max_bars: int,
    now: float | None = None,
) -> bool:
    """Fold a live quote into the current candle so the chart moves intra-bar."""
    if not candles or price <= 0:
        return False
    interval = RESOLUTION_SECONDS.get(resolution, 900)
    bucket = int((now if now is not None else time.time()) // interval) * interval
    last = candles[-1]
    last_ts = int(last["ts"])
    if last_ts == bucket:
        last["close"] = price
        last["high"] = max(float(last["high"]), price)
        last["low"] = min(float(last["low"]), price)
        return True
    if last_ts < bucket:
        previous = float(last["close"])
        candles.append(
            {
                "ts": bucket,
                "open": previous,
                "high": max(previous, price),
                "low": min(previous, price),
                "close": price,
                "volume": 0.0,
            }
        )
        if len(candles) > max_bars:
            del candles[: len(candles) - max_bars]
        return True
    return False


def _change_pct(candles: list[dict[str, Any]]) -> float | None:
    if not candles:
        return None
    last = candles[-1]
    target = int(last["ts"]) - 86400
    reference = candles[0]
    for candle in reversed(candles):
        if int(candle["ts"]) <= target:
            reference = candle
            break
    if not reference.get("close"):
        return None
    return round((float(last["close"]) / float(reference["close"]) - 1) * 100, 2)


@dataclass
class LiveState:
    epic: str
    resolution: str = settings.flags_resolution
    candles_15m: list[dict[str, Any]] = field(default_factory=list)
    candles_daily: list[dict[str, Any]] = field(default_factory=list)
    flags_15m: list[dict[str, Any]] = field(default_factory=list)
    flags_daily: list[dict[str, Any]] = field(default_factory=list)
    prediction: dict[str, Any] | None = None
    sentiment: float = 0.0
    bid: float | None = None
    offer: float | None = None
    last_price: float | None = None
    last_update: float = 0.0
    source: str = "offline"
    dirty: bool = False
    last_analysis: float = 0.0
    last_sentiment_load: float = 0.0
    last_prediction_persist: float = 0.0
    flags_sig_15m: tuple = ()
    flags_sig_daily: tuple = ()
    prediction_sig: tuple | None = None


class LiveEngine:
    def __init__(self) -> None:
        self._states: dict[str, LiveState] = {}
        self._subscribers: dict[str, int] = {}
        self._listeners: dict[str, set[asyncio.Queue]] = {}
        self._pending_unsub: dict[str, asyncio.Task[None]] = {}
        self._client: BaseCapitalClient | None = None
        self._stream: CapitalStreamFeed | None = None
        self._tasks: list[asyncio.Task[None]] = []
        self._source = "offline"
        self._started = False
        self._mock_rng = random.Random(7)

    # ------------------------------------------------------------------
    # lifecycle
    # ------------------------------------------------------------------
    async def start(self) -> None:
        if not settings.live_enabled or self._started:
            return
        self._started = True
        try:
            self._client = get_capital_client()
        except Exception as exc:
            logger.warning("Live engine sin cliente de mercado: %s", exc)

        if settings.data_source.lower() == "capital" and self._client is not None:
            self._source = "poll" if settings.live_source in ("auto", "poll") else "offline"
            if settings.live_source in ("auto", "stream"):
                self._stream = CapitalStreamFeed(
                    self._client,
                    self._on_ohlc,
                    self._on_quote,
                    self._on_status,
                )
                await self._stream.start()
            if settings.live_source in ("auto", "poll"):
                self._tasks.append(
                    asyncio.create_task(self._poll_loop(), name="moneygame-live-poll")
                )
            self._tasks.append(
                asyncio.create_task(self._reconcile_loop(), name="moneygame-live-reconcile")
            )

        self._tasks.append(
            asyncio.create_task(self._push_loop(), name="moneygame-live-push")
        )
        self._tasks.append(
            asyncio.create_task(self._persist_loop(), name="moneygame-live-persist")
        )
        logger.info("Live engine activo (source=%s)", self._source)

    async def toggle(self) -> None:
        """Activa o desactiva el motor live en tiempo real."""
        if settings.live_enabled:
            settings.live_enabled = False
            if self._started:
                await self.stop()
            return

        settings.live_enabled = True
        if not self._started:
            await self.start()

    async def stop(self) -> None:
        if not self._started:
            return
        self._started = False
        if self._stream is not None:
            await self._stream.stop()
            self._stream = None
        for task in self._tasks:
            task.cancel()
        for task in self._tasks:
            try:
                await task
            except asyncio.CancelledError:
                pass
        self._tasks.clear()
        try:
            await asyncio.to_thread(self._persist_sync, list(self._states), True)
        except Exception:
            logger.exception("No se pudo persistir el estado live al apagar")
        if self._client is not None:
            try:
                await self._client.close()
            except Exception:
                pass
            self._client = None
        self._source = "offline"

    # ------------------------------------------------------------------
    # subscriptions / listeners
    # ------------------------------------------------------------------
    async def activate(self, epic: str, resolution: str | None = None) -> bool:
        epic = epic.strip().upper()
        resolution = resolution or settings.flags_resolution
        self._subscribers[epic] = self._subscribers.get(epic, 0) + 1
        pending = self._pending_unsub.pop(epic, None)
        if pending is not None:
            pending.cancel()

        state = self._states.get(epic)
        if state is None or state.resolution != resolution:
            state = self._db_load_state(epic, resolution=resolution)
        if state is None:
            self._subscribers[epic] = max(0, self._subscribers[epic] - 1)
            return False

        if not state.candles_15m:
            await self._backfill(epic, resolution=resolution)
        else:
            self._analyze(state)
        await self._refresh_stream_subscription()
        return True

    async def deactivate(self, epic: str) -> None:
        epic = epic.strip().upper()
        count = self._subscribers.get(epic, 0) - 1
        if count > 0:
            self._subscribers[epic] = count
            return
        self._subscribers.pop(epic, None)
        if not self._started:
            return
        task = self._pending_unsub.get(epic)
        if task is not None:
            task.cancel()
        self._pending_unsub[epic] = asyncio.create_task(
            self._delayed_unsubscribe(epic),
            name=f"moneygame-live-unsub-{epic}",
        )

    async def _delayed_unsubscribe(self, epic: str) -> None:
        try:
            await asyncio.sleep(max(0, int(settings.live_focus_grace_seconds)))
            if self._subscribers.get(epic, 0) > 0:
                return
            self._pending_unsub.pop(epic, None)
            await self._refresh_stream_subscription()
        except asyncio.CancelledError:
            return

    def add_listener(self, epic: str, queue: asyncio.Queue) -> None:
        self._listeners.setdefault(epic.strip().upper(), set()).add(queue)

    def remove_listener(self, epic: str, queue: asyncio.Queue) -> None:
        bucket = self._listeners.get(epic.strip().upper())
        if bucket is None:
            return
        bucket.discard(queue)
        if not bucket:
            self._listeners.pop(epic.strip().upper(), None)

    def _focus_epics(self) -> set[str]:
        active = {epic for epic, count in self._subscribers.items() if count > 0}
        return active | set(self._pending_unsub)

    async def _refresh_stream_subscription(self) -> None:
        if self._stream is not None:
            await self._stream.set_epics(self._focus_epics())

    async def on_instrument_added(self, epic: str) -> None:
        epic = epic.strip().upper()
        self._states.pop(epic, None)
        if self._subscribers.get(epic, 0) > 0:
            self._db_load_state(epic)
            await self._backfill(epic)
            await self._refresh_stream_subscription()

    async def on_instrument_removed(self, epic: str) -> None:
        epic = epic.strip().upper()
        self._states.pop(epic, None)
        self._subscribers.pop(epic, None)
        self._pending_unsub.pop(epic, None)
        self._broadcast(
            epic,
            {"type": "status", "epic": epic, "connected": False, "source": "offline"},
        )
        await self._refresh_stream_subscription()

    # ------------------------------------------------------------------
    # feed callbacks
    # ------------------------------------------------------------------
    async def _on_status(self, source: str, connected: bool, message: str | None) -> None:
        if source == "stream" and connected:
            self._source = "stream"
        elif settings.live_source == "stream":
            self._source = "offline"
        else:
            self._source = "poll"
        for state in self._states.values():
            if state.source != "offline":
                state.source = self._source
        self._broadcast_all(
            {
                "type": "status",
                "connected": connected,
                "source": self._source,
                "message": message,
            }
        )
        if source == "stream" and connected:
            for epic in list(self._focus_epics()):
                asyncio.create_task(self._backfill(epic), name=f"moneygame-live-backfill-{epic}")

    def _on_ohlc(self, payload: dict[str, Any]) -> None:
        epic = str(payload.get("epic") or "").upper()
        resolution = str(payload.get("resolution") or "")
        if not epic or not resolution:
            return
        state = self._states.get(epic)
        if state is None:
            state = self._db_load_state(epic)
        if state is None:
            return
        try:
            candle = {
                "ts": int(payload["t"]) // 1000,
                "open": float(payload["o"]),
                "high": float(payload["h"]),
                "low": float(payload["l"]),
                "close": float(payload["c"]),
                "volume": 0.0,
            }
        except (KeyError, TypeError, ValueError):
            return

        changed = False
        if resolution == state.resolution:
            changed = _merge_candle(state.candles_15m, candle, settings.candles_15m)
        elif resolution == settings.daily_resolution:
            changed = _merge_candle(state.candles_daily, candle, settings.candles_daily)
        if not changed:
            return

        state.last_price = float(candle["close"])
        state.last_update = time.time()
        state.source = "stream"
        state.dirty = True

    def _on_quote(self, payload: dict[str, Any]) -> None:
        epic = str(payload.get("epic") or "").upper()
        if not epic:
            return
        state = self._states.get(epic)
        if state is None:
            state = self._db_load_state(epic)
        if state is None:
            return
        try:
            bid = float(payload.get("bid")) if payload.get("bid") is not None else None
            offer = float(payload.get("ofr")) if payload.get("ofr") is not None else None
        except (TypeError, ValueError):
            return
        state.bid = bid
        state.offer = offer
        if bid is not None and bid > 0:
            state.last_price = bid
            _merge_quote(
                state.candles_15m,
                bid,
                state.resolution,
                settings.candles_15m,
            )
            if state.resolution != settings.daily_resolution:
                _merge_quote(
                    state.candles_daily,
                    bid,
                    settings.daily_resolution,
                    settings.candles_daily,
                )
        state.last_update = time.time()
        state.source = "stream"
        state.dirty = True

    # ------------------------------------------------------------------
    # analysis / push / snapshots
    # ------------------------------------------------------------------
    def _analyze(
        self, state: LiveState, db: Session | None = None, instrument: Instrument | None = None
    ) -> None:
        flags_15m = detect_flags(
            state.candles_15m,
            state.resolution,
            flags_candles_15m=settings.flags_candles_15m,
            flags_candles_daily=settings.flags_candles_daily,
            flags_grace_minutes=settings.flags_grace_minutes,
        )
        flags_daily = detect_flags(
            state.candles_daily,
            settings.daily_resolution,
            flags_candles_15m=settings.flags_candles_15m,
            flags_candles_daily=settings.flags_candles_daily,
            flags_grace_minutes=settings.flags_grace_minutes,
        )
        prediction = predict_next_flag(
            flags_15m,
            flags_daily,
            state.sentiment,
            settings.flags_lookback,
            candles_15m=state.candles_15m,
            now_ts=int(time.time()),
            persist=(db is not None and instrument is not None and state.last_price is not None),
            db=db,
            instrument_id=instrument.id if instrument else None,
            resolution=state.resolution,
            price_at_prediction=state.last_price,
        )
        for flag in flags_15m + flags_daily:
            flag["id"] = _live_flag_id(flag)
        state.flags_15m = flags_15m
        state.flags_daily = flags_daily
        state.prediction = prediction
        state.last_analysis = time.time()

    async def _push_loop(self) -> None:
        last_eval = 0.0
        while True:
            await asyncio.sleep(max(0.1, float(settings.live_push_seconds)))
            now = time.time()
            db = SessionLocal()
            try:
                for epic, state in list(self._states.items()):
                    if self._subscribers.get(epic, 0) <= 0 or not state.dirty:
                        continue
                    instrument = db.query(Instrument).filter_by(epic=epic).one_or_none()
                    if (
                        state.prediction is None
                        or now - state.last_analysis >= max(0.2, float(settings.live_analysis_seconds))
                    ):
                        self._analyze(state, db=db, instrument=instrument)
                    self._broadcast(epic, self._build_update(state))
                    state.dirty = False

                # Evaluate pending predictions every 30 seconds
                if int(now) - int(last_eval) >= 30:
                    current_prices = {
                        epic: state.last_price
                        for epic, state in self._states.items()
                        if state.last_price is not None
                    }
                    evaluated = evaluate_pending_predictions(db, current_prices)
                    if evaluated:
                        logger.info("Evaluated %d pending predictions", evaluated)
                    last_eval = now
            finally:
                db.close()

    def _build_update(self, state: LiveState) -> dict[str, Any]:
        return {
            "type": "update",
            "epic": state.epic,
            "resolution": state.resolution,
            "last_price": state.last_price,
            "change_pct": _change_pct(state.candles_15m),
            "bid": state.bid,
            "offer": state.offer,
            "candle_15m": state.candles_15m[-1] if state.candles_15m else None,
            "candle_daily": state.candles_daily[-1] if state.candles_daily else None,
            "flags": state.flags_15m,
            "prediction": state.prediction,
            "sentiment": state.sentiment,
            "last_update": int(state.last_update or time.time()),
            "source": state.source,
        }

    async def snapshot(
        self, epic: str, lookback: int | None = None, resolution: str | None = None
    ) -> dict[str, Any] | None:
        return await asyncio.to_thread(
            self._snapshot_sync, epic.strip().upper(), lookback, resolution
        )

    def _snapshot_sync(
        self,
        epic: str,
        lookback: int | None = None,
        resolution: str | None = None,
    ) -> dict[str, Any] | None:
        resolution = resolution or settings.flags_resolution
        db = SessionLocal()
        try:
            detail = get_instrument_detail(db, epic, lookback, resolution=resolution)
        finally:
            db.close()
        if detail is None:
            return None
        data = detail.model_dump()
        state = self._states.get(epic)
        if state is not None and state.resolution == resolution:
            data.update(
                {
                    "last_price": state.last_price if state.last_price is not None else data.get("last_price"),
                    "change_pct": _change_pct(state.candles_15m),
                    "sentiment": state.sentiment,
                    "flags": state.flags_15m,
                    "prediction": state.prediction,
                    "candles_15m": state.candles_15m or data.get("candles_15m", []),
                    "candles_daily": state.candles_daily or data.get("candles_daily", []),
                }
            )
        data["live"] = {
            "connected": self._source in ("stream", "mock"),
            "source": state.source if state is not None else self._source,
            "resolution": resolution,
            "last_update": int(state.last_update or time.time()) if state is not None else int(time.time()),
        }
        return data

    def status(self) -> dict[str, Any]:
        return {
            "enabled": settings.live_enabled,
            "started": self._started,
            "source": self._source,
            "connected": self._source in ("stream", "mock"),
            "focused": sorted(self._focus_epics()),
            "subscribers": dict(self._subscribers),
        }

    # ------------------------------------------------------------------
    # REST fallback / reconciliation / mock
    # ------------------------------------------------------------------
    async def _poll_loop(self) -> None:
        while True:
            await asyncio.sleep(max(1.0, float(settings.live_poll_seconds)))
            if self._source == "stream" or self._client is None:
                continue
            for epic in list(self._focus_epics()):
                if self._subscribers.get(epic, 0) <= 0:
                    continue
                try:
                    await self._reconcile_epic(epic, self._client)
                    self._source = "poll"
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.warning("Polling %s fallo: %s", epic, exc)

    async def _reconcile_loop(self) -> None:
        while True:
            await asyncio.sleep(max(5, int(settings.live_reconcile_seconds)))
            if self._source not in ("stream", "poll") or self._client is None:
                continue
            for epic in list(self._focus_epics()):
                if self._subscribers.get(epic, 0) <= 0:
                    continue
                try:
                    await self._reconcile_epic(epic, self._client)
                    state = self._states.get(epic)
                    if state is not None and time.time() - state.last_sentiment_load > 60:
                        self._load_sentiment(state)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.warning("Reconciliacion %s fallo: %s", epic, exc)

    async def _reconcile_epic(self, epic: str, client: BaseCapitalClient) -> None:
        state = self._states.get(epic)
        if state is None:
            state = self._db_load_state(epic)
        if state is None:
            return
        changed = False
        for resolution, max_bars, target, cap in (
            (state.resolution, 2, state.candles_15m, settings.candles_15m),
            (settings.daily_resolution, 2, state.candles_daily, settings.candles_daily),
        ):
            candles = await client.get_latest_candles(epic, resolution, max_bars)
            for candle in candles:
                changed = _merge_candle(target, candle, cap) or changed
        if changed:
            state.last_update = time.time()
            state.source = self._source
            state.dirty = True
            db = SessionLocal()
            try:
                instrument = db.query(Instrument).filter_by(epic=epic).one_or_none()
                self._analyze(state, db=db, instrument=instrument)
            finally:
                db.close()

    async def _backfill(self, epic: str, resolution: str | None = None) -> None:
        state = self._states.get(epic)
        if state is None:
            state = self._db_load_state(epic, resolution=resolution)
        if state is None or self._client is None:
            return
        try:
            res = resolution or state.resolution
            candles = await self._client.get_candles(epic, res, settings.candles_15m)
            if candles:
                existing = state.candles_15m
                merged = _series(existing + candles, settings.candles_15m)
                state.candles_15m = merged
            self._analyze(state)
            state.dirty = True
            state.last_update = time.time()
            state.source = self._source
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Backfill %s fallo: %s", epic, exc)

    async def _mock_loop(self) -> None:
        while True:
            await asyncio.sleep(1.0)
            now = time.time()
            for epic in list(self._focus_epics()):
                if self._subscribers.get(epic, 0) <= 0:
                    continue
                state = self._states.get(epic)
                if state is None:
                    state = self._db_load_state(epic)
                if state is None:
                    continue
                if not state.candles_15m:
                    await self._backfill(epic)
                    continue

                last = dict(state.candles_15m[-1])
                interval = RESOLUTION_SECONDS.get(settings.flags_resolution, 900)
                current_bucket = int(now // interval) * interval
                if current_bucket > int(last["ts"]):
                    last = {
                        "ts": current_bucket,
                        "open": last["close"],
                        "high": last["close"],
                        "low": last["close"],
                        "close": last["close"],
                        "volume": 0.0,
                    }
                    state.candles_15m.append(last)
                    state.candles_15m = state.candles_15m[-settings.candles_15m :]

                close = float(last["close"])
                delta = close * self._mock_rng.uniform(-0.0008, 0.0008)
                close = max(0.0001, close + delta)
                last["close"] = round(close, 4)
                last["high"] = round(max(float(last["high"]), close), 4)
                last["low"] = round(min(float(last["low"]), close), 4)
                last["volume"] = round(float(last.get("volume", 0.0)) + self._mock_rng.uniform(100, 1000), 2)
                state.candles_15m[-1] = last
                spread = max(0.0001, close * 0.0005)
                state.bid = round(close - spread, 4)
                state.offer = round(close + spread, 4)
                state.last_price = round(close, 4)
                state.last_update = now
                state.source = "mock"
                state.dirty = True
                self._source = "mock"

    # ------------------------------------------------------------------
    # SQLite persistence
    # ------------------------------------------------------------------
    async def _persist_loop(self) -> None:
        while True:
            await asyncio.sleep(max(1, int(settings.live_persist_seconds)))
            dirty = [epic for epic, state in self._states.items() if state.dirty]
            if not dirty:
                continue
            for epic in dirty:
                state = self._states.get(epic)
                if state is not None:
                    state.dirty = False
            try:
                await asyncio.to_thread(self._persist_sync, dirty, False)
            except Exception:
                logger.exception("Persistencia live fallida")
                for epic in dirty:
                    state = self._states.get(epic)
                    if state is not None:
                        state.dirty = True

    def _persist_sync(self, epics: list[str], force: bool) -> None:
        if not epics:
            return
        db = SessionLocal()
        now = time.time()
        try:
            for epic in epics:
                state = self._states.get(epic)
                if state is None:
                    continue
                instrument = db.query(Instrument).filter_by(epic=epic).one_or_none()
                if instrument is None:
                    continue

                for resolution, candles in (
                    (state.resolution, state.candles_15m),
                    (settings.daily_resolution, state.candles_daily),
                ):
                    for candle in candles[-3:]:
                        self._upsert_candle(db, instrument, resolution, candle)

                sig_15m = _flag_signature(state.flags_15m)
                if force or sig_15m != state.flags_sig_15m:
                    self._replace_flags(
                        db, instrument, state.resolution, state.flags_15m
                    )
                    state.flags_sig_15m = sig_15m

                sig_daily = _flag_signature(state.flags_daily)
                if force or sig_daily != state.flags_sig_daily:
                    self._replace_flags(
                        db, instrument, settings.daily_resolution, state.flags_daily
                    )
                    state.flags_sig_daily = sig_daily

                prediction = state.prediction
                if prediction is not None:
                    prediction_sig = (
                        prediction.get("direction"),
                        round(float(prediction.get("probability", 0.0)), 4),
                        prediction.get("rationale"),
                        json.dumps(prediction.get("components", {}), sort_keys=True),
                    )
                    if force or (
                        now - state.last_prediction_persist >= 60
                        and prediction_sig != state.prediction_sig
                    ):
                        db.add(
                            Prediction(
                                instrument_id=instrument.id,
                                resolution=state.resolution,
                                direction=prediction["direction"],
                                probability=float(prediction["probability"]),
                                rationale=prediction.get("rationale", ""),
                                components=json.dumps(prediction.get("components", {})),
                            )
                        )
                        state.last_prediction_persist = now
                        state.prediction_sig = prediction_sig
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def _upsert_candle(
        db,
        instrument: Instrument,
        resolution: str,
        candle: dict[str, Any],
    ) -> None:
        """Upsert atómico para evitar StaleDataError bajo concurrencia con refresh_all."""
        ts = int(candle["ts"])
        stmt = (
            sqlite_insert(Candle)
            .values(
                instrument_id=instrument.id,
                resolution=resolution,
                ts=ts,
                open=float(candle["open"]),
                high=float(candle["high"]),
                low=float(candle["low"]),
                close=float(candle["close"]),
                volume=float(candle.get("volume", 0.0)),
            )
            .on_conflict_do_update(
                index_elements=["instrument_id", "resolution", "ts"],
                set_={
                    "open": float(candle["open"]),
                    "high": float(candle["high"]),
                    "low": float(candle["low"]),
                    "close": float(candle["close"]),
                    "volume": float(candle.get("volume", 0.0)),
                },
            )
        )
        db.execute(stmt)

    @staticmethod
    def _replace_flags(
        db,
        instrument: Instrument,
        resolution: str,
        flags: list[dict[str, Any]],
    ) -> None:
        db.query(Flag).filter_by(instrument_id=instrument.id, resolution=resolution).delete()
        for flag in flags:
            payload = {key: value for key, value in flag.items() if key != "id"}
            db.add(Flag(instrument_id=instrument.id, **payload))

    # ------------------------------------------------------------------
    # SQLite hydration
    # ------------------------------------------------------------------
    def _db_load_state(self, epic: str, resolution: str | None = None) -> LiveState | None:
        resolution = resolution or settings.flags_resolution
        db = SessionLocal()
        try:
            instrument = db.query(Instrument).filter_by(epic=epic).one_or_none()
            if instrument is None:
                return None

            def load_candles(resolution: str) -> list[dict[str, Any]]:
                rows = (
                    db.query(Candle)
                    .filter_by(instrument_id=instrument.id, resolution=resolution)
                    .order_by(Candle.ts.asc())
                    .all()
                )
                return [
                    {
                        "ts": row.ts,
                        "open": row.open,
                        "high": row.high,
                        "low": row.low,
                        "close": row.close,
                        "volume": row.volume,
                    }
                    for row in rows
                ]

            def load_flags(resolution: str) -> list[dict[str, Any]]:
                rows = (
                    db.query(Flag)
                    .filter_by(instrument_id=instrument.id, resolution=resolution)
                    .order_by(Flag.pole_start_ts.asc())
                    .all()
                )
                return [
                    {
                        "id": row.id,
                        "resolution": row.resolution,
                        "direction": row.direction,
                        "status": row.status,
                        "pole_start_ts": row.pole_start_ts,
                        "pole_end_ts": row.pole_end_ts,
                        "flag_start_ts": row.flag_start_ts,
                        "flag_end_ts": row.flag_end_ts,
                        "breakout_ts": row.breakout_ts,
                        "pole_height": row.pole_height,
                        "flag_range": row.flag_range,
                        "retracement": row.retracement,
                        "quality": row.quality,
                        "target": row.target,
                        "stop": row.stop,
                    }
                    for row in rows
                ]

            state = LiveState(
                epic=epic,
                resolution=resolution,
                candles_15m=load_candles(resolution),
                candles_daily=load_candles(settings.daily_resolution),
                flags_15m=load_flags(resolution),
                flags_daily=load_flags(settings.daily_resolution),
                source=self._source,
            )
            state.flags_sig_15m = _flag_signature(state.flags_15m)
            state.flags_sig_daily = _flag_signature(state.flags_daily)
            if state.candles_15m:
                state.last_price = float(state.candles_15m[-1]["close"])

            latest = (
                db.query(Prediction)
                .filter_by(instrument_id=instrument.id)
                .order_by(Prediction.created_at.desc(), Prediction.id.desc())
                .first()
            )
            if latest is not None:
                try:
                    components = json.loads(latest.components or "{}")
                except json.JSONDecodeError:
                    components = {}
                state.prediction = {
                    "direction": latest.direction,
                    "probability": latest.probability,
                    "rationale": latest.rationale,
                    "components": components,
                }
                state.last_prediction_persist = time.time()
                state.prediction_sig = (
                    latest.direction,
                    round(float(latest.probability), 4),
                    latest.rationale,
                    json.dumps(components, sort_keys=True),
                )

            self._load_sentiment(state, db, instrument)
            self._states[epic] = state
            return state
        finally:
            db.close()

    def _load_sentiment(
        self,
        state: LiveState,
        db=None,
        instrument: Instrument | None = None,
    ) -> None:
        own_db = db is None
        db = db or SessionLocal()
        try:
            if instrument is None:
                instrument = db.query(Instrument).filter_by(epic=state.epic).one_or_none()
            if instrument is None:
                return
            rows = (
                db.query(NewsItem)
                .filter_by(instrument_id=instrument.id)
                .order_by(NewsItem.published_at.desc())
                .limit(10)
                .all()
            )
            if rows:
                state.sentiment = round(sum(row.sentiment for row in rows) / len(rows), 4)
            state.last_sentiment_load = time.time()
        finally:
            if own_db:
                db.close()

    # ------------------------------------------------------------------
    # broadcasting
    # ------------------------------------------------------------------
    def _broadcast(self, epic: str, message: dict[str, Any]) -> None:
        for queue in list(self._listeners.get(epic, ())):
            self._put(queue, message)

    def _broadcast_all(self, message: dict[str, Any]) -> None:
        for queues in list(self._listeners.values()):
            for queue in list(queues):
                self._put(queue, message)

    @staticmethod
    def _put(queue: asyncio.Queue, message: dict[str, Any]) -> None:
        try:
            queue.put_nowait(message)
            return
        except asyncio.QueueFull:
            pass
        try:
            queue.get_nowait()
        except asyncio.QueueEmpty:
            pass
        try:
            queue.put_nowait(message)
        except asyncio.QueueFull:
            pass
