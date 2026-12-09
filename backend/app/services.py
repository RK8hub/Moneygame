"""Orchestration: fetch data, detect flags, gather news, predict, persist."""

from __future__ import annotations

import asyncio
import json
import logging
import math
import time
from typing import Any

from sqlalchemy.orm import Session

from .analysis.flags import detect_flags
from .analysis.predictor import predict_next_candle, predict_next_flag
from .analysis.candle_feedback import evaluate_candle_predictions, record_candle_prediction, stats as candle_prediction_stats
from .analysis.candle_model import asset_stats as candle_asset_stats, calibrate as calibrate_candle_prediction
from .capital.client import BaseCapitalClient, CapitalError, get_capital_client
from .capital.client import RESOLUTION_SECONDS
from .config import settings
from .db import Candle, Flag, Instrument, NewsItem, Prediction
from .news.provider import BaseNewsProvider, get_news_provider
from .schemas import (
    CandleOut,
    FlagOut,
    InstrumentDetail,
    InstrumentSummary,
    NewsOut,
    PredictionOut,
)
from .trading import runtime_config

logger = logging.getLogger("moneygame.services")

# One refresh at a time (background scheduler + manual endpoint + startup seed).
_refresh_lock = asyncio.Lock()
refresh_state: dict[str, Any] = {
    "last_started_at": None,
    "last_finished_at": None,
    "last_error": None,
    "last_counts": None,
}


def is_refreshing() -> bool:
    """Indica si hay un refresco en curso."""
    return bool(refresh_state.get("last_started_at") and not refresh_state.get("last_finished_at"))


def schedule_refresh() -> None:
    """Marca que se debe disparar un refresco en el próximo ciclo del scheduler."""
    refresh_state["schedule_pending"] = True


def _store_candles(db: Session, instrument: Instrument, resolution: str, candles: list[dict]) -> None:
    db.query(Candle).filter_by(instrument_id=instrument.id, resolution=resolution).delete()
    for candle in candles:
        db.add(
            Candle(
                instrument_id=instrument.id,
                resolution=resolution,
                ts=int(candle["ts"]),
                open=float(candle["open"]),
                high=float(candle["high"]),
                low=float(candle["low"]),
                close=float(candle["close"]),
                volume=float(candle.get("volume", 0.0)),
            )
        )
    db.flush()


def _store_flags(db: Session, instrument: Instrument, resolution: str, flags: list[dict]) -> None:
    db.query(Flag).filter_by(instrument_id=instrument.id, resolution=resolution).delete()
    for flag in flags:
        db.add(Flag(instrument_id=instrument.id, **flag))
    db.flush()


def _store_news(db: Session, instrument: Instrument, news: list[dict]) -> None:
    db.query(NewsItem).filter_by(instrument_id=instrument.id).delete()
    seen: set[str] = set()
    for item in news:
        title = item.get("title", "").strip()
        if not title or title in seen:
            continue
        seen.add(title)
        db.add(
            NewsItem(
                instrument_id=instrument.id,
                title=title,
                url=item.get("url", ""),
                source=item.get("source", ""),
                published_at=int(item.get("published_at", time.time())),
                summary=item.get("summary", ""),
                sentiment=float(item.get("sentiment", 0.0)),
            )
        )
    db.flush()


def _average_sentiment(news: list[dict]) -> float:
    if not news:
        return 0.0
    return round(sum(float(item.get("sentiment", 0.0)) for item in news) / len(news), 4)


def analyze_candles(
    candles_15m: list[dict],
    candles_daily: list[dict],
    sentiment: float,
    lookback: int | None = None,
) -> tuple[list[dict], list[dict], dict]:
    """Detect flags and predict the next one for an already-loaded series."""
    flags_15m = detect_flags(
        candles_15m,
        settings.flags_resolution,
        flags_candles_15m=settings.flags_candles_15m,
        flags_candles_daily=settings.flags_candles_daily,
        flags_grace_minutes=settings.flags_grace_minutes,
    )
    flags_daily = detect_flags(
        candles_daily,
        settings.daily_resolution,
        flags_candles_15m=settings.flags_candles_15m,
        flags_candles_daily=settings.flags_candles_daily,
        flags_grace_minutes=settings.flags_grace_minutes,
    )
    prediction = predict_next_flag(
        flags_15m,
        flags_daily,
        sentiment,
        lookback or settings.flags_lookback,
        candles_15m=candles_15m,
        resolution=settings.flags_resolution,
    )
    return flags_15m, flags_daily, prediction


async def refresh_instrument(
    db: Session,
    instrument: Instrument,
    client: BaseCapitalClient | None = None,
    provider: BaseNewsProvider | None = None,
) -> dict:
    own_client = client is None
    client = client or get_capital_client()
    provider = provider or get_news_provider()
    total_flags = 0
    total_news = 0
    try:
        detected_by_resolution: dict[str, list[dict]] = {}
        candles_by_resolution: dict[str, list[dict]] = {}
        resolutions = runtime_config.all_resolutions()
        for resolution in resolutions:
            max_bars = settings.candles_daily if RESOLUTION_SECONDS.get(resolution) == 86400 else settings.candles_15m
            try:
                candles = await client.get_candles(instrument.epic, resolution, max_bars)
            except CapitalError as exc:
                logger.warning("Candles no disponibles para %s %s: %s", instrument.epic, resolution, exc)
                candles = []
            candles_by_resolution[resolution] = candles
            _store_candles(db, instrument, resolution, candles)
            detected = detect_flags(
                candles,
                resolution,
                flags_candles_15m=settings.flags_candles_15m,
                flags_candles_daily=settings.flags_candles_daily,
                flags_grace_minutes=settings.flags_grace_minutes,
            )
            _store_flags(db, instrument, resolution, detected)
            detected_by_resolution[resolution] = detected
            total_flags += len(detected)

        try:
            news = await provider.fetch(instrument.epic, instrument.name, instrument.symbol)
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("Noticias no disponibles para %s: %s", instrument.epic, exc)
            news = []
        _store_news(db, instrument, news)
        total_news += len(news)

        sentiment = _average_sentiment(news)
        flags_15m = detected_by_resolution.get(settings.flags_resolution, [])
        flags_daily = detected_by_resolution.get(settings.daily_resolution, [])
        candles_15m = candles_by_resolution.get(settings.flags_resolution, [])
        prediction = predict_next_flag(
            flags_15m,
            flags_daily,
            sentiment,
            settings.flags_lookback,
            candles_15m=candles_15m,
            resolution=settings.flags_resolution,
        )
        db.add(
            Prediction(
                instrument_id=instrument.id,
                resolution=settings.flags_resolution,
                direction=prediction["direction"],
                probability=prediction["probability"],
                rationale=prediction["rationale"],
                components=json.dumps(prediction["components"]),
            )
        )
        db.commit()
        return {"flags": total_flags, "news": total_news}
    finally:
        if own_client:
            await client.close()


async def _refresh_all(db: Session) -> dict:
    instruments = (
        db.query(Instrument).filter_by(active=True).order_by(Instrument.symbol.asc()).all()
    )
    if not instruments:
        return {"instruments": 0, "flags": 0, "news": 0, "source": settings.data_source}

    client = get_capital_client()
    provider = get_news_provider()
    total_flags = 0
    total_news = 0
    try:
        for idx, instrument in enumerate(instruments):
            result = await refresh_instrument(db, instrument, client=client, provider=provider)
            total_flags += result["flags"]
            total_news += result["news"]
            # Pequeña separación entre instrumentos para no golpear el rate limit del broker.
            if idx + 1 < len(instruments):
                await asyncio.sleep(0.5)
    finally:
        await client.close()

    return {
        "instruments": len(instruments),
        "flags": total_flags,
        "news": total_news,
        "source": settings.data_source,
    }


async def refresh_all(db: Session) -> dict:
    """Serialize refreshes and keep a small status snapshot for /api/health."""
    async with _refresh_lock:
        refresh_state["last_started_at"] = int(time.time())
        refresh_state["last_error"] = None
        try:
            result = await _refresh_all(db)
        except CapitalError as exc:
            refresh_state["last_error"] = f"CapitalError: {exc}"
            logger.error("Refresco fallido: %s", exc)
            raise
        except Exception as exc:
            refresh_state["last_error"] = f"{type(exc).__name__}: {exc}"
            logger.exception("Refresco fallido")
            raise
        finally:
            refresh_state["last_finished_at"] = int(time.time())
        refresh_state["last_counts"] = result
        return result


async def refresh_one(db: Session, instrument: Instrument) -> dict:
    """Refresh a single instrument under the same lock used by the scheduler."""
    async with _refresh_lock:
        refresh_state["last_started_at"] = int(time.time())
        refresh_state["last_error"] = None
        try:
            result = await refresh_instrument(db, instrument)
        except CapitalError as exc:
            refresh_state["last_error"] = f"CapitalError: {exc}"
            logger.error("Refresco de %s fallido: %s", instrument.epic, exc)
            raise
        except Exception as exc:
            refresh_state["last_error"] = f"{type(exc).__name__}: {exc}"
            logger.exception("Refresco de %s fallido", instrument.epic)
            raise
        finally:
            refresh_state["last_finished_at"] = int(time.time())
        refresh_state["last_counts"] = {
            "instruments": 1,
            "flags": result["flags"],
            "news": result["news"],
            "source": settings.data_source,
        }
        return result


def _latest_prediction(db: Session, instrument_id: int) -> PredictionOut | None:
    prediction = (
        db.query(Prediction)
        .filter_by(instrument_id=instrument_id)
        .order_by(Prediction.created_at.desc(), Prediction.id.desc())
        .first()
    )
    if prediction is None:
        return None
    try:
        components = json.loads(prediction.components or "{}")
    except json.JSONDecodeError:
        components = {}
    return PredictionOut(
        direction=prediction.direction,
        probability=prediction.probability,
        rationale=prediction.rationale,
        components=components,
    )


def _trade_skip_reason(db: Session, instrument: Instrument) -> tuple[bool, str | None]:
    """Motivo por el que el bot NO operaría esta señal (mismos umbrales que el motor)."""
    resolution = settings.flags_resolution
    interval = RESOLUTION_SECONDS.get(resolution, 900)
    last = (
        db.query(Candle)
        .filter_by(instrument_id=instrument.id, resolution=resolution)
        .order_by(Candle.ts.desc())
        .first()
    )
    flag = (
        db.query(Flag)
        .filter_by(instrument_id=instrument.id, resolution=resolution, status="completed")
        .filter(Flag.breakout_ts.isnot(None))
        .order_by(Flag.breakout_ts.desc())
        .first()
    )
    if flag is None or flag.target is None or flag.stop is None:
        return False, "sin bandera completada con ruptura en esta resolución"
    if last is None:
        return False, "sin velas para esta resolución (actualiza datos)"

    age_bars = (last.ts - flag.breakout_ts) / interval
    if age_bars < 1:
        return False, "ruptura en la vela actual (esperando cierre)"
    # En timeframes cortos (1m/5m) 3 velas expiran demasiado rápido; mínimo ~30 min.
    max_age = (
        max(settings.signal_max_age_bars, math.ceil(1800 / interval))
        if interval < 900
        else settings.signal_max_age_bars
    )
    if age_bars > max_age:
        return False, f"ruptura demasiado antigua ({age_bars:.1f} velas; máx {max_age})"
    if int(time.time()) - last.ts > 4 * interval:
        return False, "datos desactualizados (mercado cerrado?)"
    if flag.quality < settings.min_flag_quality:
        return False, f"calidad {flag.quality:.2f} < {settings.min_flag_quality:.2f}"

    direction = "buy" if flag.direction == "bull" else "sell"
    entry = float(last.close)
    risk_dist = abs(entry - flag.stop)
    reward_dist = abs(flag.target - entry)
    valid_side = (
        (direction == "buy" and flag.stop < entry < flag.target)
        or (direction == "sell" and flag.target < entry < flag.stop)
    )
    if not valid_side or risk_dist <= 0:
        return False, "el precio ya salió del rango stop/objetivo"
    rr = reward_dist / risk_dist
    if rr < settings.min_reward_risk:
        return False, f"ganancia/riesgo {rr:.2f} < {settings.min_reward_risk:.2f}"
    return True, None


def _recent_flags(db: Session, instrument_id: int, resolution: str, lookback: int) -> list[FlagOut]:
    flags = (
        db.query(Flag)
        .filter_by(instrument_id=instrument_id, resolution=resolution)
        .order_by(Flag.pole_start_ts.asc())
        .all()
    )
    return [FlagOut.model_validate(flag) for flag in flags[-lookback:]]


def _price_stats(db: Session, instrument_id: int) -> tuple[float | None, float | None]:
    candles = (
        db.query(Candle)
        .filter_by(instrument_id=instrument_id, resolution=settings.flags_resolution)
        .order_by(Candle.ts.desc())
        .limit(200)
        .all()
    )
    if not candles:
        return None, None
    last = candles[0]
    target_ts = last.ts - 86400
    reference = next((c for c in candles if c.ts <= target_ts), candles[-1])
    change_pct = (last.close / reference.close - 1) * 100 if reference.close else None
    return last.close, (round(change_pct, 2) if change_pct is not None else None)


def _news_sentiment(db: Session, instrument_id: int) -> float:
    items = (
        db.query(NewsItem)
        .filter_by(instrument_id=instrument_id)
        .order_by(NewsItem.published_at.desc())
        .limit(10)
        .all()
    )
    if not items:
        return 0.0
    return round(sum(item.sentiment for item in items) / len(items), 4)


def _summary_fields(db: Session, instrument: Instrument, lookback: int) -> dict:
    last_price, change_pct = _price_stats(db, instrument.id)
    prediction = _latest_prediction(db, instrument.id)
    if prediction is not None:
        operable, skip_reason = _trade_skip_reason(db, instrument)
        prediction = prediction.model_copy(update={"operable": operable, "skip_reason": skip_reason})
    return {
        "epic": instrument.epic,
        "name": instrument.name,
        "symbol": instrument.symbol,
        "kind": instrument.kind,
        "currency": instrument.currency,
        "last_price": last_price,
        "change_pct": change_pct,
        "sentiment": _news_sentiment(db, instrument.id),
        "flags": _recent_flags(db, instrument.id, settings.flags_resolution, lookback),
        "prediction": prediction,
    }


def list_instrument_summaries(db: Session, lookback: int | None = None) -> list[InstrumentSummary]:
    lookback = lookback or settings.flags_lookback
    instruments = (
        db.query(Instrument).filter_by(active=True).order_by(Instrument.symbol.asc()).all()
    )
    return [
        InstrumentSummary(**_summary_fields(db, instrument, lookback)) for instrument in instruments
    ]


def get_instrument_detail(
    db: Session,
    epic: str,
    lookback: int | None = None,
    resolution: str | None = None,
) -> InstrumentDetail | None:
    lookback = lookback or settings.flags_lookback
    resolution = resolution or settings.flags_resolution
    instrument = db.query(Instrument).filter_by(epic=epic).one_or_none()
    if instrument is None:
        return None

    def candle_rows(resolution: str) -> list[CandleOut]:
        rows = (
            db.query(Candle)
            .filter_by(instrument_id=instrument.id, resolution=resolution)
            .order_by(Candle.ts.asc())
            .all()
        )
        return [
            CandleOut(
                ts=row.ts,
                open=row.open,
                high=row.high,
                low=row.low,
                close=row.close,
                volume=row.volume,
            )
            for row in rows
        ]

    news_rows = (
        db.query(NewsItem)
        .filter_by(instrument_id=instrument.id)
        .order_by(NewsItem.published_at.desc())
        .limit(20)
        .all()
    )

    main_candles = candle_rows(resolution)
    raw_candle_prediction = predict_next_candle([c.model_dump() for c in main_candles])
    interval = RESOLUTION_SECONDS.get(resolution, 900)
    model = candle_asset_stats(db, instrument_id=instrument.id, resolution=resolution)
    candle_prediction = calibrate_candle_prediction(raw_candle_prediction, model)
    if main_candles and candle_prediction.get("direction") in ("bull", "bear"):
        last_ts = main_candles[-1].ts
        record_candle_prediction(
            db,
            instrument_id=instrument.id,
            resolution=resolution,
            candle_ts=last_ts + interval,
            direction=candle_prediction["direction"],
            probability=float(candle_prediction["probability"]),
            components=candle_prediction.get("components"),
        )
        evaluate_candle_predictions(db, instrument_id=instrument.id, resolution=resolution)
    c_stats = candle_prediction_stats(db, instrument_id=instrument.id, resolution=resolution)
    c_stats["model"] = model
    return InstrumentDetail(
        **_summary_fields(db, instrument, lookback),
        candles_15m=main_candles,
        candles_daily=candle_rows(settings.daily_resolution),
        news=[NewsOut.model_validate(item) for item in news_rows],
        resolution=resolution,
        candle_prediction=candle_prediction,
        candle_prediction_stats=c_stats,
    )


async def add_instrument(db: Session, epic: str) -> InstrumentSummary:
    epic = epic.strip().upper()
    client = get_capital_client()
    provider = get_news_provider()
    async with _refresh_lock:
        try:
            market = await client.get_market(epic)
            if market is None:
                raise ValueError("Instrumento no encontrado")
            instrument = db.query(Instrument).filter_by(epic=epic).one_or_none()
            if instrument is None:
                instrument = Instrument(
                    epic=epic,
                    name=market.get("name") or epic,
                    symbol=market.get("symbol") or epic,
                    kind=market.get("kind") or "INSTRUMENT",
                    currency=market.get("currency") or "USD",
                    active=True,
                )
                db.add(instrument)
                db.flush()
            else:
                instrument.name = market.get("name") or instrument.name
                instrument.symbol = market.get("symbol") or instrument.symbol
                instrument.kind = market.get("kind") or instrument.kind
                instrument.currency = market.get("currency") or instrument.currency
                instrument.active = True
            db.commit()
            started = int(time.time())
            result = await refresh_instrument(db, instrument, client=client, provider=provider)
            refresh_state["last_started_at"] = started
            refresh_state["last_finished_at"] = int(time.time())
            refresh_state["last_error"] = None
            refresh_state["last_counts"] = {
                "instruments": 1,
                "flags": result["flags"],
                "news": result["news"],
                "source": settings.data_source,
            }
            db.refresh(instrument)
            return InstrumentSummary(**_summary_fields(db, instrument, settings.flags_lookback))
        finally:
            await client.close()


def remove_instrument(db: Session, epic: str) -> bool:
    epic = epic.strip().upper()
    instrument = db.query(Instrument).filter_by(epic=epic).one_or_none()
    if instrument is None:
        return False
    db.query(Prediction).filter_by(instrument_id=instrument.id).delete()
    db.query(Flag).filter_by(instrument_id=instrument.id).delete()
    db.query(NewsItem).filter_by(instrument_id=instrument.id).delete()
    db.query(Candle).filter_by(instrument_id=instrument.id).delete()
    db.delete(instrument)
    db.commit()
    return True
