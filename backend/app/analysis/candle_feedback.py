"""Registro y evaluación de predicciones de próxima vela.

Guarda un marcador por vela pronosticada y lo resuelve cuando la vela cierra,
para medir acierto real (base para ajustar pesos después).
"""

from __future__ import annotations

import time

import json
from typing import Any

from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from ..capital.client import RESOLUTION_SECONDS
from ..db import Candle, CandlePrediction


def record_candle_prediction(
    db: Session,
    *,
    instrument_id: int,
    resolution: str,
    candle_ts: int,
    direction: str,
    probability: float,
    components: dict[str, Any] | None = None,
) -> None:
    existing = (
        db.query(CandlePrediction)
        .filter_by(instrument_id=instrument_id, resolution=resolution, candle_ts=candle_ts)
        .first()
    )
    if existing is not None:
        return
    row = CandlePrediction(
        instrument_id=instrument_id,
        resolution=resolution,
        candle_ts=candle_ts,
        direction=direction,
        probability=float(probability),
        components=json.dumps(components or {}, ensure_ascii=False),
    )
    db.add(row)
    try:
        db.commit()
    except (IntegrityError, OperationalError):
        db.rollback()


def evaluate_candle_predictions(db: Session, *, instrument_id: int, resolution: str) -> int:
    pending = (
        db.query(CandlePrediction)
        .filter_by(instrument_id=instrument_id, resolution=resolution)
        .filter(CandlePrediction.actual_direction.is_(None))
        .all()
    )
    if not pending:
        return 0
    done = 0
    interval = RESOLUTION_SECONDS.get(resolution, 900)
    now = int(time.time())
    for pred in pending:
        if pred.candle_ts + interval > now:
            continue  # la vela aún no ha cerrado
        candle = (
            db.query(Candle)
            .filter_by(instrument_id=instrument_id, resolution=resolution, ts=pred.candle_ts)
            .first()
        )
        if candle is None:
            continue
        actual = "bull" if float(candle.close) >= float(candle.open) else "bear"
        pred.actual_direction = actual
        pred.correct = actual == pred.direction
        pred.evaluated_at = pred.candle_ts
        done += 1
    if done:
        try:
            db.commit()
        except OperationalError:
            db.rollback()
            return 0
    return done


def stats(db: Session, *, instrument_id: int, resolution: str, limit: int = 12) -> dict[str, Any]:
    rows = (
        db.query(CandlePrediction)
        .filter_by(instrument_id=instrument_id, resolution=resolution)
        .order_by(CandlePrediction.candle_ts.desc())
        .limit(max(limit, 200))
        .all()
    )
    evaluated = [r for r in rows if r.correct is not None]
    hits = sum(1 for r in evaluated if r.correct)
    n = len(evaluated)
    pending = (
        db.query(CandlePrediction)
        .filter_by(instrument_id=instrument_id, resolution=resolution)
        .filter(CandlePrediction.actual_direction.is_(None))
        .count()
    )
    recent = []
    for r in rows[:limit]:
        recent.append(
            {
                "candle_ts": r.candle_ts,
                "direction": r.direction,
                "probability": r.probability,
                "actual_direction": r.actual_direction,
                "correct": r.correct,
            }
        )
    recent_n = min(n, 30)
    recent_hits = sum(1 for r in evaluated[:30] if r.correct)
    by_dir: dict[str, dict[str, Any]] = {}
    for d in ("bull", "bear"):
        dr = [r for r in evaluated if r.direction == d]
        dn = len(dr)
        dh = sum(1 for r in dr if r.correct)
        by_dir[d] = {"n": dn, "hits": dh, "hit_rate": (dh / dn) if dn else None}
    hit_rate = (hits / n) if n else None
    mode = "insufficient"
    if n >= 12 and hit_rate is not None:
        if hit_rate < 0.42:
            mode = "inverted"
        elif hit_rate < 0.52:
            mode = "weak"
        else:
            mode = "normal"
    return {
        "n": n,
        "hits": hits,
        "hit_rate": hit_rate,
        "pending": pending,
        "recent": recent,
        "recent_n": recent_n,
        "recent_hit_rate": (recent_hits / recent_n) if recent_n else None,
        "by_direction": by_dir,
        "mode": mode,
    }
