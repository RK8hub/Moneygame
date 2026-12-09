from __future__ import annotations

import asyncio
import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .capital.client import CapitalError, get_capital_client
from .config import settings
from .db import Instrument, SessionLocal
from .schemas import (
    AccountOut,
    FlagSettingsRequest,
    FlagSettingsResponse,
    InstrumentCreate,
    InstrumentDetail,
    InstrumentSummary,
    MarketSearchResult,
    RefreshResult,
)
from .services import (
    add_instrument,
    get_instrument_detail,
    list_instrument_summaries,
    refresh_all,
    refresh_one,
    refresh_state,
    remove_instrument,
)

router = APIRouter(prefix="/api")
logger = logging.getLogger("moneygame.api")


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _live(request: Request):
    return getattr(request.app.state, "live", None)


@router.get("/health")
def health(request: Request, db: Session = Depends(get_db)) -> dict:
    live = _live(request)
    return {
        "status": "ok",
        "data_source": settings.data_source,
        "news_provider": settings.news_provider,
        "auto_refresh": settings.auto_refresh,
        "refresh_interval_seconds": max(30, settings.refresh_interval_seconds),
        "capital_credentials_complete": settings.capital_credentials_complete,
        "watchlist_count": db.query(Instrument).filter_by(active=True).count(),
        "refresh": refresh_state,
        "live": live.status() if live is not None else None,
    }


@router.get("/live/status")
def live_status(request: Request) -> dict:
    live = _live(request)
    if live is None:
        return {"enabled": False, "started": False, "source": "offline"}
    return live.status()


@router.post("/live/toggle")
async def live_toggle(request: Request) -> dict:
    live = _live(request)
    if live is None:
        return {"enabled": False, "started": False, "source": "offline", "error": "Live engine no disponible"}
    try:
        await live.toggle()
    except Exception as exc:
        return {"enabled": settings.live_enabled, "error": str(exc), **live.status()}
    return {"enabled": settings.live_enabled, **live.status()}


@router.get("/account", response_model=AccountOut)
async def account() -> AccountOut:
    client = get_capital_client()
    try:
        info = await client.get_account_info()
        return AccountOut(**info)
    except CapitalError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    finally:
        await client.close()


@router.get("/markets/search", response_model=list[MarketSearchResult])
async def search_markets(
    q: str = Query(..., min_length=1),
    limit: int = Query(default=settings.search_limit, ge=1, le=25),
) -> list[MarketSearchResult]:
    client = get_capital_client()
    try:
        results = await client.search_markets(q, limit=limit)
        return [MarketSearchResult(**item) for item in results]
    except CapitalError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    finally:
        await client.close()


@router.get("/instruments", response_model=list[InstrumentSummary])
def list_instruments(
    lookback: int | None = Query(default=None, ge=1, le=20),
    db: Session = Depends(get_db),
) -> list[InstrumentSummary]:
    """Active instruments with their last N flags and next-flag prediction."""
    return list_instrument_summaries(db, lookback)


@router.post("/instruments", response_model=InstrumentSummary)
async def create_instrument(
    body: InstrumentCreate,
    request: Request,
    db: Session = Depends(get_db),
) -> InstrumentSummary:
    epic = body.epic.strip().upper()
    existing = db.query(Instrument).filter_by(epic=epic, active=True).one_or_none()
    if existing is None:
        active_count = db.query(Instrument).filter_by(active=True).count()
        if active_count >= settings.max_watchlist:
            raise HTTPException(status_code=400, detail="Watchlist llena")
    try:
        summary = await add_instrument(db, epic)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except CapitalError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    live = _live(request)
    if live is not None:
        await live.on_instrument_added(epic)
    return summary


@router.delete("/instruments/{epic}")
async def delete_instrument(
    epic: str,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    epic = epic.strip().upper()
    if not remove_instrument(db, epic):
        raise HTTPException(status_code=404, detail=f"Instrumento '{epic}' no encontrado")
    live = _live(request)
    if live is not None:
        await live.on_instrument_removed(epic)
    return {"removed": True}


@router.get("/instruments/{epic}", response_model=InstrumentDetail)
async def instrument_detail(
    epic: str,
    request: Request,
    lookback: int | None = Query(default=None, ge=1, le=20),
    resolution: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> InstrumentDetail:
    live = _live(request)
    if live is not None and settings.live_enabled:
        detail = await live.snapshot(epic.upper(), lookback, resolution)
    else:
        detail = get_instrument_detail(db, epic.upper(), lookback, resolution)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"Instrumento '{epic}' no encontrado")
    return detail


@router.post("/refresh", response_model=RefreshResult)
async def refresh(
    epic: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> RefreshResult:
    """Re-fetch candles, news and recompute flags + predictions."""
    try:
        if epic:
            instrument = db.query(Instrument).filter_by(epic=epic.upper(), active=True).one_or_none()
            if instrument is None:
                raise HTTPException(status_code=404, detail=f"Instrumento '{epic}' no encontrado")
            result = await refresh_one(db, instrument)
            return RefreshResult(instruments=1, flags=result["flags"], news=result["news"], source=settings.data_source)
        result = await refresh_all(db)
    except CapitalError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return RefreshResult(**result)


@router.get("/settings/flags", response_model=FlagSettingsResponse)
def get_flag_settings() -> FlagSettingsResponse:
    return FlagSettingsResponse(
        flags_candles_15m=int(settings.flags_candles_15m),
        flags_candles_daily=int(settings.flags_candles_daily),
        flags_grace_minutes=int(settings.flags_grace_minutes),
    )


@router.post("/settings/flags", response_model=FlagSettingsResponse)
def set_flag_settings(payload: FlagSettingsRequest) -> FlagSettingsResponse:
    if payload.flags_candles_15m < 1:
        raise HTTPException(status_code=400, detail="flags_candles_15m debe ser >= 1")
    if payload.flags_candles_daily < 1:
        raise HTTPException(status_code=400, detail="flags_candles_daily debe ser >= 1")
    if payload.flags_grace_minutes < 0:
        raise HTTPException(status_code=400, detail="flags_grace_minutes debe ser >= 0")

    settings.flags_candles_15m = payload.flags_candles_15m
    settings.flags_candles_daily = payload.flags_candles_daily
    settings.flags_grace_minutes = payload.flags_grace_minutes

    return FlagSettingsResponse(
        flags_candles_15m=int(settings.flags_candles_15m),
        flags_candles_daily=int(settings.flags_candles_daily),
        flags_grace_minutes=int(settings.flags_grace_minutes),
    )


async def _live_sender(websocket: WebSocket, outbox: asyncio.Queue[Any]) -> None:
    while True:
        message = await outbox.get()
        await websocket.send_json(message)


@router.websocket("/live")
async def live_socket(websocket: WebSocket) -> None:
    """Focused-instrument live stream for the dashboard."""
    await websocket.accept()
    live = getattr(websocket.app.state, "live", None)
    if live is None or not settings.live_enabled:
        await websocket.send_json(
            {
                "type": "status",
                "connected": False,
                "source": "offline",
                "message": "Live desactivado",
            }
        )
        await websocket.close()
        return

    outbox: asyncio.Queue[Any] = asyncio.Queue(maxsize=50)
    sender = asyncio.create_task(_live_sender(websocket, outbox), name="moneygame-live-sender")
    epic: str | None = None
    try:
        while True:
            message = await websocket.receive_json()
            message_type = message.get("type")

            if message_type == "subscribe":
                new_epic = str(message.get("epic") or "").strip().upper()
                if not new_epic:
                    continue
                new_resolution = str(message.get("resolution") or "").strip().upper() or None
                new_lookback = message.get("lookback")
                if new_lookback is not None:
                    try:
                        new_lookback = int(new_lookback)
                        if new_lookback < 1 or new_lookback > 20:
                            new_lookback = None
                    except (TypeError, ValueError):
                        new_lookback = None
                if epic is not None:
                    live.remove_listener(epic, outbox)
                    await live.deactivate(epic)
                activated = await live.activate(new_epic, new_resolution)
                if not activated:
                    epic = None
                    await outbox.put(
                        {
                            "type": "status",
                            "epic": new_epic,
                            "connected": False,
                            "source": "offline",
                            "message": "Instrumento no encontrado",
                        }
                    )
                    continue
                epic = new_epic
                live.add_listener(epic, outbox)
                snapshot = await live.snapshot(epic, lookback=new_lookback, resolution=new_resolution)
                if snapshot is not None:
                    await outbox.put(
                        {
                            "type": "snapshot",
                            "epic": epic,
                            "detail": snapshot,
                            "live": snapshot.get("live"),
                        }
                    )
                await outbox.put(
                    {
                        "type": "status",
                        "epic": epic,
                        "connected": live.status()["connected"],
                        "source": live.status()["source"],
                    }
                )

            elif message_type == "unsubscribe":
                target = str(message.get("epic") or epic or "").strip().upper()
                if target:
                    live.remove_listener(target, outbox)
                    await live.deactivate(target)
                    if target == epic:
                        epic = None

            elif message_type == "ping":
                await outbox.put({"type": "pong"})

    except WebSocketDisconnect:
        pass
    except Exception:
        logger.exception("Error en WebSocket live")
    finally:
        if epic is not None:
            live.remove_listener(epic, outbox)
            await live.deactivate(epic)
        sender.cancel()
        try:
            await sender
        except asyncio.CancelledError:
            pass
