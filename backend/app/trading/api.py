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


@router.post("/heartbeat")
def heartbeat() -> dict:
    """El frontend avisa de que sigue vivo; sin esto el bot no opera."""
    return engine.record_heartbeat()


class ConfigUpdate(BaseModel):
    interval_seconds: int | None = None
    thresholds: dict | None = None
    mode: str | None = None


def _config_view(db: Session) -> dict:
    return {
        "mode": runtime_config.trading_mode(),
        "interval_seconds": runtime_config.trading_interval_seconds(),
        "min_interval_seconds": runtime_config.MIN_INTERVAL_SECONDS,
        "max_interval_seconds": runtime_config.MAX_INTERVAL_SECONDS,
        "supervisor_ttl_seconds": runtime_config.supervisor_ttl_seconds(),
        "thresholds": runtime_config.thresholds(),
        "supervisor": engine.supervisor_status(),
    }


@router.get("/config")
def get_config(db: Session = Depends(get_db)) -> dict:
    return _config_view(db)


@router.put("/config")
def put_config(body: ConfigUpdate, db: Session = Depends(get_db)) -> dict:
    try:
        if body.mode is not None:
            runtime_config.set_trading_mode(db, body.mode)
        if body.interval_seconds is not None:
            runtime_config.set_trading_interval(db, body.interval_seconds)
        if body.thresholds:
            runtime_config.set_thresholds(db, body.thresholds)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _config_view(db)


@router.get("/account")
async def account(db: Session = Depends(get_db)) -> dict:
    """Balance de la cuenta en uso: paper (simulado) o demo (Capital.com)."""
    try:
        return await engine.get_account(db)
    except CapitalError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


class BalanceUpdate(BaseModel):
    amount: float | None = None
    reset: bool = False


@router.post("/balance")
def set_balance(body: BalanceUpdate, db: Session = Depends(get_db)) -> dict:
    """Ajusta el balance paper local (simulado)."""
    if settings.trading_mode.lower() == "demo":
        raise HTTPException(
            status_code=400,
            detail="En modo demo usa /api/trading/demo/topup para el balance ficticio de Capital",
        )
    try:
        if body.reset:
            balance = engine.reset_paper_balance(db)
        elif body.amount is not None:
            balance = engine.set_paper_balance(db, body.amount)
        else:
            raise engine.TradingError("Indica un importe o pide reset")
    except engine.TradingError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"mode": "paper", "balance": round(balance, 2)}


class TopUpRequest(BaseModel):
    amount: float


@router.post("/demo/topup")
async def demo_topup(body: TopUpRequest) -> dict:
    """Añade fondos ficticios a la cuenta DEMO de Capital.com."""
    if settings.trading_mode.lower() != "demo":
        raise HTTPException(status_code=400, detail="topUp solo aplica en modo demo")
    if settings.data_source.lower() != "capital":
        raise HTTPException(status_code=400, detail="topUp requiere DATA_SOURCE=capital")
    try:
        result = await engine.top_up_demo(body.amount)
    except CapitalError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {"mode": "demo", **result}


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


@router.post("/enable")
async def enable(db: Session = Depends(get_db)) -> dict:
    enabled = engine.set_enabled(db, True)
    result = await engine.run_cycle(db)
    return {"enabled": enabled, "run": result}


@router.post("/disable")
def disable(db: Session = Depends(get_db)) -> dict:
    enabled = engine.set_enabled(db, False)
    return {"enabled": enabled}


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
        "refreshing": is_refreshing(),
        "min_trades_to_learn": settings.min_trades_to_learn,
    }


@router.get("/resolutions")
def get_resolutions(db: Session = Depends(get_db)) -> dict:
    return _resolution_config(db)


@router.get("/summary")
def trading_summary(db: Session = Depends(get_db)) -> dict:
    """Resumen completo del trading para el dashboard de trading."""
    return {
        "status": engine.get_status(db),
        "open_trades": [engine.trade_view(db, t) for t in db.query(Trade).filter_by(status="open", mode=settings.trading_mode).all()],
        "closed_trades": [engine.trade_view(db, t) for t in db.query(Trade).filter_by(status="closed", mode=settings.trading_mode).order_by(Trade.closed_at.desc(), Trade.id.desc()).limit(50).all()],
        "decisions": list(engine.decisions),
        "resolutions": _resolution_config(db),
    }


@router.put("/resolutions")
async def put_resolutions(body: ResolutionUpdate, db: Session = Depends(get_db)) -> dict:
    try:
        runtime_config.save(db, main=body.main, trading=body.trading)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    schedule_refresh()  # descarga las velas de las resoluciones nuevas
    return _resolution_config(db)
