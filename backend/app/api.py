from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from .capital.client import CapitalError, get_capital_client
from .config import settings
from .db import Instrument, SessionLocal
from .schemas import (
    AccountOut,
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


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@router.get("/health")
def health(db: Session = Depends(get_db)) -> dict:
    return {
        "status": "ok",
        "data_source": settings.data_source,
        "news_provider": settings.news_provider,
        "auto_refresh": settings.auto_refresh,
        "refresh_interval_seconds": max(30, settings.refresh_interval_seconds),
        "capital_credentials_complete": settings.capital_credentials_complete,
        "watchlist_count": db.query(Instrument).filter_by(active=True).count(),
        "refresh": refresh_state,
    }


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
    db: Session = Depends(get_db),
) -> InstrumentSummary:
    epic = body.epic.strip().upper()
    existing = db.query(Instrument).filter_by(epic=epic, active=True).one_or_none()
    if existing is None:
        active_count = db.query(Instrument).filter_by(active=True).count()
        if active_count >= settings.max_watchlist:
            raise HTTPException(status_code=400, detail="Watchlist llena")
    try:
        return await add_instrument(db, epic)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except CapitalError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.delete("/instruments/{epic}")
def delete_instrument(epic: str, db: Session = Depends(get_db)) -> dict:
    if not remove_instrument(db, epic):
        raise HTTPException(status_code=404, detail=f"Instrumento '{epic}' no encontrado")
    return {"removed": True}


@router.get("/instruments/{epic}", response_model=InstrumentDetail)
def instrument_detail(
    epic: str,
    lookback: int | None = Query(default=None, ge=1, le=20),
    db: Session = Depends(get_db),
) -> InstrumentDetail:
    detail = get_instrument_detail(db, epic.upper(), lookback)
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
