"""Router de trading: estado, operaciones, decisiones y resolución."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from . import runtime_config
from ..api import get_db
from ..capital.client import CapitalError
from ..config import settings
from ..db import Trade
from . import engine
from ..services import is_refreshing, schedule_refresh

router = APIRouter(prefix="/api/trading")


@router.get("/status")
def status(db: Session = Depends(get_db)) -> dict:
    return engine.get_status(db)


@router.get("/trades")
def trades(
    status: str | None = Query(default=None, pattern="^(open|closed)$"),
    resolution: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[dict]:
    query = db.query(Trade)
    if status:
        query = query.filter_by(status=status)
    if resolution:
        query = query.filter_by(resolution=resolution.upper())
    rows = query.order_by(Trade.opened_at.desc(), Trade.id.desc()).limit(limit).all()
    return [engine.trade_view(db, t) for t in rows]


@router.get("/decisions")
def decisions() -> list[dict]:
    return list(engine.decisions)


@router.post("/pause")
def pause(db: Session = Depends(get_db)) -> dict:
    engine.set_paused(db, True)
    return {"paused": True}


@router.post("/resume")
def resume(db: Session = Depends(get_db)) -> dict:
    engine.set_paused(db, False)
    return {"paused": False}


@router.post("/run")
async def run_now(db: Session = Depends(get_db)) -> dict:
    return await engine.run_cycle(db)


@router.post("/trades/{trade_id}/close")
async def close_trade(trade_id: int, db: Session = Depends(get_db)) -> dict:
    try:
        trade = await engine.close_trade_now(db, trade_id)
    except engine.TradingError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except CapitalError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return engine.trade_view(db, trade)


# --------------------------------------------------------------------------- #
# Resolución (temporalidad)
# --------------------------------------------------------------------------- #
class ResolutionUpdate(BaseModel):
    main: str | None = None  # resolución del gráfico/analisis
    trading: list[str] | None = None  # resoluciones en las que opera el bot


def _resolution_config(db: Session) -> dict:
    return {
        "main": settings.flags_resolution,
        "trading": settings.trade_resolution_list,
        "daily": settings.daily_resolution,
        "available": runtime_config.available(),
        "stats": engine.resolution_stats(db),
        "refresh_seconds": runtime_config.effective_refresh_seconds(),
        "refreshing": services.is_refreshing(),
        "min_trades_to_learn": settings.min_trades_to_learn,
    }


@router.get("/resolutions")
def get_resolutions(db: Session = Depends(get_db)) -> dict:
    return _resolution_config(db)


@router.put("/resolutions")
async def put_resolutions(body: ResolutionUpdate, db: Session = Depends(get_db)) -> dict:
    try:
        runtime_config.save(db, main=body.main, trading=body.trading)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    services.schedule_refresh()  # descarga las velas de las resoluciones nuevas
    return _resolution_config(db)
