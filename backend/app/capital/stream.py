"""Capital.com WebSocket market-data feed.

The feed owns one persistent connection per process. It subscribes to the
focused epics (the instrument currently open in the dashboard) and forwards
normalized ``quote`` and ``ohlc.event`` payloads to the live engine.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
import random
import time
from collections.abc import Awaitable, Callable
from typing import Any

import websockets

from ..config import settings
from .client import BaseCapitalClient, CapitalError

logger = logging.getLogger("moneygame.capital.stream")

OhlcCallback = Callable[[dict[str, Any]], Awaitable[None] | None]
QuoteCallback = Callable[[dict[str, Any]], Awaitable[None] | None]
StatusCallback = Callable[[str, bool, str | None], Awaitable[None] | None]


async def _maybe_await(value: Any) -> None:
    if inspect.isawaitable(value):
        await value


class CapitalStreamFeed:
    def __init__(
        self,
        client: BaseCapitalClient,
        on_ohlc: OhlcCallback,
        on_quote: QuoteCallback,
        on_status: StatusCallback,
    ) -> None:
        self.client = client
        self._on_ohlc = on_ohlc
        self._on_quote = on_quote
        self._on_status = on_status
        self._ws: Any = None
        self._task: asyncio.Task[None] | None = None
        self._sender_task: asyncio.Task[None] | None = None
        self._heartbeat_task: asyncio.Task[None] | None = None
        self._outbox: asyncio.Queue[str | None] = asyncio.Queue()
        self._send_lock = asyncio.Lock()
        self._desired: set[str] = set()
        self._subscribed: set[str] = set()
        self._connected = False
        self._stop = asyncio.Event()
        self._backoff = 1.0
        self._correlation = 0

    @property
    def connected(self) -> bool:
        return self._connected

    async def start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._stop.clear()
        self._task = asyncio.create_task(self._run(), name="moneygame-capital-stream")

    async def stop(self) -> None:
        self._stop.set()
        ws = self._ws
        if ws is not None:
            try:
                await ws.close()
            except Exception:
                pass
        task = self._task
        self._task = None
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    async def set_epics(self, epics: list[str] | set[str]) -> None:
        desired = {epic.strip().upper() for epic in epics if epic and epic.strip()}
        if desired == self._desired:
            return
        self._desired = desired
        if self._connected:
            await self._sync_subscriptions()

    async def _sync_subscriptions(self) -> None:
        add = self._desired - self._subscribed
        remove = self._subscribed - self._desired
        if add:
            await self._subscribe(add)
        if remove:
            await self._unsubscribe(remove)
        self._subscribed = set(self._desired)

    async def _subscribe(self, epics: set[str] | list[str]) -> None:
        values = sorted(set(epics))
        if not values:
            return
        await self._send("marketData.subscribe", {"epics": values})
        await self._send(
            "OHLCMarketData.subscribe",
            {
                "epics": values,
                "resolutions": [settings.flags_resolution, settings.daily_resolution],
                "type": "classic",
            },
        )

    async def _unsubscribe(self, epics: set[str] | list[str]) -> None:
        values = sorted(set(epics))
        if not values:
            return
        await self._send("marketData.unsubscribe", {"epics": values})
        await self._send(
            "OHLCMarketData.unsubscribe",
            {
                "epics": values,
                "resolutions": [settings.flags_resolution, settings.daily_resolution],
                "type": "classic",
            },
        )

    async def _send(self, destination: str, payload: dict[str, Any] | None = None) -> None:
        if not self._connected:
            return
        self._correlation += 1
        tokens = self.client.session_tokens
        frame: dict[str, Any] = {
            "destination": destination,
            "correlationId": str(self._correlation),
            "cst": tokens.get("cst"),
            "securityToken": tokens.get("securityToken"),
        }
        if payload is not None:
            frame["payload"] = payload
        await self._outbox.put(json.dumps(frame))

    async def _run(self) -> None:
        while not self._stop.is_set():
            try:
                await self.client.ensure_session()
                if not self.client.session_tokens.get("cst"):
                    raise CapitalError("Capital.com session has no CST token")
                async with websockets.connect(
                    settings.capital_streaming_url_resolved,
                    ping_interval=20,
                    ping_timeout=20,
                    max_size=2**22,
                ) as ws:
                    self._ws = ws
                    self._connected = True
                    self._backoff = 1.0
                    self._subscribed = set()
                    self._sender_task = asyncio.create_task(
                        self._sender_loop(ws), name="moneygame-stream-sender"
                    )
                    self._heartbeat_task = asyncio.create_task(
                        self._heartbeat_loop(), name="moneygame-stream-heartbeat"
                    )
                    logger.info("Capital.com stream conectado")
                    await _maybe_await(self._on_status("stream", True, None))
                    if self._desired:
                        await self._subscribe(self._desired)
                        self._subscribed = set(self._desired)
                    async for raw in ws:
                        await self._handle_raw(raw)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("Capital.com stream: %s", exc)
                await _maybe_await(self._on_status("poll", False, str(exc)))
            finally:
                was_connected = self._connected
                self._connected = False
                self._ws = None
                for task in (self._sender_task, self._heartbeat_task):
                    if task is not None:
                        task.cancel()
                        try:
                            await task
                        except asyncio.CancelledError:
                            pass
                self._sender_task = None
                self._heartbeat_task = None
                if was_connected and not self._stop.is_set():
                    await _maybe_await(self._on_status("poll", False, "stream closed"))
            if self._stop.is_set():
                break
            delay = min(settings.live_reconnect_max_seconds, self._backoff)
            delay += random.uniform(0.0, 0.75)
            self._backoff = min(
                settings.live_reconnect_max_seconds, max(1.0, self._backoff * 2.0)
            )
            logger.info("Reconectando stream en %.1fs", delay)
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=delay)
            except asyncio.TimeoutError:
                pass

    async def _sender_loop(self, ws: Any) -> None:
        while True:
            message = await self._outbox.get()
            if message is None:
                return
            async with self._send_lock:
                await ws.send(message)

    async def _heartbeat_loop(self) -> None:
        while True:
            await asyncio.sleep(max(30, int(settings.live_heartbeat_seconds)))
            try:
                last_auth = float(getattr(self.client, "last_auth_at", 0.0))
                if time.time() - last_auth > 480:
                    await self.client.ensure_session(force=True)
                    if self._desired:
                        # Refresh the tokens held by the server-side subscription.
                        await self._subscribe(self._desired)
                await self._send("ping")
            except Exception as exc:
                logger.warning("Stream heartbeat fallido: %s", exc)
                ws = self._ws
                if ws is not None:
                    try:
                        await ws.close()
                    except Exception:
                        pass
                return

    async def _handle_raw(self, raw: str | bytes) -> None:
        try:
            message = json.loads(raw)
        except (TypeError, ValueError):
            logger.debug("Frame WS no JSON: %r", raw)
            return
        if not isinstance(message, dict):
            return

        destination = message.get("destination")
        status = message.get("status")
        payload = message.get("payload")
        if not isinstance(payload, dict):
            payload = {}

        if status and status != "OK":
            logger.warning("Capital.com WS %s -> %s", destination, status)
            return

        if destination == "ohlc.event":
            price_type = payload.get("priceType")
            if price_type and price_type != settings.live_price_type:
                return
            await _maybe_await(self._on_ohlc(payload))
        elif destination == "quote":
            await _maybe_await(self._on_quote(payload))
        elif destination == "ping":
            logger.debug("Capital.com WS pong")
        else:
            logger.debug("Capital.com WS frame %s", destination)
