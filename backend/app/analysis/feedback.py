"""Sistema de aprendizaje determinista para predicciones de banderas.

Registra cada predicción con sus componentes, evalúa después si fue correcta
y recalibra los pesos del predictor basándose en el historial real de aciertos.

Todo es determinista: mismo historial → mismos pesos ajustados. No hay LLM.
"""

from __future__ import annotations

import json
import logging
import math
import time
from typing import Any

from sqlalchemy.orm import Session

from ..config import settings
from ..db import Instrument, Prediction, PredictionOutcome, SessionLocal

logger = logging.getLogger("moneygame.feedback")

# Pesos iniciales del predictor (suma 1.0). Se recalibran automáticamente.
DEFAULT_WEIGHTS = {
    "forming_quality": 0.35,
    "momentum": 0.20,
    "sentiment_alignment": 0.20,
    "daily_agreement": 0.08,
    "last_flag_quality": 0.05,
    "volume_ratio": 0.06,
    "atr_ratio": 0.04,
    "time_decay": 0.02,
}

# Umbral mínimo de confianza para considerar una predicción "confiable"
MIN_CONFIDENCE = 0.55

# Ventana de evaluación: una predicción se considera cumplida si el precio
# toca el objetivo o el stop dentro de esta ventana (en segundos)
EVALUATION_WINDOW_SECONDS = 4 * 3600  # 4 horas por defecto


def _sigmoid(z: float) -> float:
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    e = math.exp(z)
    return e / (1.0 + e)


def _components_with_price(components: dict[str, Any], price_at_prediction: float) -> str:
    payload = dict(components)
    payload.setdefault("price_at_prediction", price_at_prediction)
    return json.dumps(payload, sort_keys=True)


def _parse_components(raw: str) -> dict[str, Any]:
    try:
        data = json.loads(raw or "{}")
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def record_prediction(
    db: Session,
    instrument_id: int,
    resolution: str,
    direction: str,
    probability: float,
    rationale: str,
    components: dict[str, Any],
    price_at_prediction: float,
) -> int:
    """Guarda una predicción con contexto para evaluación posterior."""
    row = Prediction(
        instrument_id=instrument_id,
        resolution=resolution,
        direction=direction,
        probability=probability,
        rationale=rationale,
        components=_components_with_price(components, price_at_prediction),
    )
    db.add(row)
    db.flush()
    return row.id


def evaluate_pending_predictions(db: Session, current_prices: dict[str, float]) -> int:
    """
    Evalúa predicciones pendientes usando target/stop de la bandera vigente.

    Conservador: solo crea outcome cuando hay resultado (target/stop alcanzado).
    """
    from ..db import Flag

    pending = (
        db.query(Prediction)
        .outerjoin(PredictionOutcome, Prediction.id == PredictionOutcome.prediction_id)
        .filter(PredictionOutcome.prediction_id.is_(None))
        .all()
    )

    evaluated = 0
    now = int(time.time())

    for pred in pending:
        instrument = db.query(Instrument).filter_by(id=pred.instrument_id).first()
        if instrument is None:
            continue

        current_price = current_prices.get(instrument.epic)
        if current_price is None or current_price <= 0:
            continue

        comps = _parse_components(pred.components or "{}")
        entry_price = comps.get("price_at_prediction")
        try:
            entry_price = float(entry_price) if entry_price is not None else None
        except (TypeError, ValueError):
            entry_price = None
        if entry_price is None or entry_price <= 0:
            # Sin precio de entrada no se puede evaluar con precisión; se omite.
            continue

        flag = (
            db.query(Flag)
            .filter_by(instrument_id=instrument.id, resolution=pred.resolution)
            .order_by(Flag.flag_end_ts.desc())
            .first()
        )
        if flag is None or flag.target is None or flag.stop is None:
            continue

        actual_direction: str | None = None
        correct: bool | None = None
        if pred.direction == "bull":
            if current_price >= flag.target:
                actual_direction, correct = "bull", True
            elif current_price <= flag.stop:
                actual_direction, correct = "bear", False
        elif pred.direction == "bear":
            if current_price <= flag.target:
                actual_direction, correct = "bear", True
            elif current_price >= flag.stop:
                actual_direction, correct = "bull", False
        else:
            continue

        if correct is None:
            continue

        pct_change = round((current_price - entry_price) / entry_price * 100, 4)
        outcome = PredictionOutcome(
            prediction_id=pred.id,
            instrument_id=instrument.id,
            resolution=pred.resolution,
            predicted_direction=pred.direction,
            predicted_probability=pred.probability,
            actual_direction=actual_direction,
            correct=correct,
            price_at_prediction=entry_price,
            price_at_evaluation=current_price,
            pct_change=pct_change,
            evaluated_at=now,
            components_snapshot=json.dumps(comps, sort_keys=True),
        )
        db.add(outcome)
        evaluated += 1

    if evaluated:
        db.commit()
    return evaluated


def recalibrate_weights(db: Session) -> dict[str, float]:
    """
    Recalibra los pesos del predictor basándose en el historial de resultados.

    Usa un enfoque de regresión logística simplificada: para cada factor
    (quality, momentum, sentiment, daily_agreement, etc.), calcula la correlación
    entre ese factor y si la predicción fue correcta, y ajusta el peso en
    consecuencia.

    Devuelve los nuevos pesos.
    """
    outcomes = (
        db.query(PredictionOutcome)
        .filter(PredictionOutcome.correct.is_not(None))
        .all()
    )

    if len(outcomes) < 10:
        # No hay suficientes datos para recalibrar
        return dict(DEFAULT_WEIGHTS)

    # Agrupar por resolución para pesos por resolución
    by_resolution: dict[str, list[PredictionOutcome]] = {}
    for o in outcomes:
        by_resolution.setdefault(o.resolution, []).append(o)

    new_weights: dict[str, float] = {}

    # Para cada característica, calcular correlación con acierto
    feature_names = [
        "forming_quality",
        "momentum",
        "sentiment_alignment",
        "daily_agreement",
        "last_flag_quality",
        "volume_ratio",
        "atr_ratio",
        "time_decay",
    ]

    correlations: dict[str, float] = {}
    for feat in feature_names:
        xs: list[float] = []
        ys: list[float] = []  # 1.0 correct, 0.0 incorrect
        for o in outcomes:
            comps = json.loads(o.components_snapshot or "{}")
            val = comps.get(feat, 0.0)
            if isinstance(val, (int, float)):
                xs.append(float(val))
                ys.append(1.0 if o.correct else 0.0)

        if len(xs) < 5:
            correlations[feat] = 0.0
            continue

        mean_x = sum(xs) / len(xs)
        mean_y = sum(ys) / len(ys)

        cov = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys)) / len(xs)
        var_x = sum((x - mean_x) ** 2 for x in xs) / len(xs)
        if var_x > 0:
            corr = cov / var_x
        else:
            corr = 0.0
        correlations[feat] = corr

    # Convertir correlaciones en pesos (normalizados a sumar 1.0)
    raw_weights: dict[str, float] = {}
    total_abs = 0.0
    for feat in feature_names:
        # Solo usar correlación positiva; si es negativa, peso cero
        w = max(0.0, correlations.get(feat, 0.0))
        raw_weights[feat] = w
        total_abs += w

    if total_abs > 0:
        for feat in feature_names:
            new_weights[feat] = raw_weights[feat] / total_abs
    else:
        new_weights = dict(DEFAULT_WEIGHTS)

    # Asegurar que todas las claves existen
    for k in DEFAULT_WEIGHTS:
        if k not in new_weights:
            new_weights[k] = DEFAULT_WEIGHTS[k]

    logger.info("Recalibrated weights: %s", new_weights)
    return new_weights


def get_current_weights(db: Session | None = None) -> dict[str, float]:
    """Devuelve los pesos actuales. Si hay DB, intenta recalibrar."""
    if db is not None:
        try:
            return recalibrate_weights(db)
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("Recalibration failed: %s", exc)
    return dict(DEFAULT_WEIGHTS)


def compute_adaptive_probability(
    state: dict[str, Any],
    weights: dict[str, float] | None = None,
) -> tuple[float, dict[str, float]]:
    """
    Calcula la probabilidad usando pesos adaptativos.

    state: dict con las features (quality, momentum, sentiment_alignment,
           daily_agreement, last_flag_quality, volume_ratio, atr_ratio,
           time_decay).
    weights: pesos a usar. Si es None, usa DEFAULT_WEIGHTS.

    Retorna (probability, weighted_components) donde weighted_components
    muestra la contribución de cada factor.
    """
    if weights is None:
        weights = dict(DEFAULT_WEIGHTS)

    # Normalizar cada feature a rango [-1, 1] aproximadamente
    quality = _clamp01(float(state.get("quality", 0.5))) * 2.0 - 1.0  # [-1, 1]
    momentum = _clamp01(float(state.get("momentum", 0.0))) * 2.0 - 1.0  # [-1, 1]
    sentiment = float(state.get("sentiment_alignment", 0.0))  # ya está en [-1, 1]
    daily = float(state.get("daily_agreement", 0.0))  # ya está en [-1, 1]
    last_q = _clamp01(float(state.get("last_flag_quality", 0.5))) * 2.0 - 1.0  # [-1,1]
    volume = _clamp01(float(state.get("volume_ratio", 0.5))) * 2.0 - 1.0  # [-1,1]
    atr = _clamp01(float(state.get("atr_ratio", 0.5))) * 2.0 - 1.0  # [-1,1]
    time_decay = float(state.get("time_decay", 0.0))  # [-1,1] (más negativo = más viejo)

    weighted_sum = (
        weights.get("forming_quality", 0.35) * quality
        + weights.get("momentum", 0.20) * momentum
        + weights.get("sentiment_alignment", 0.20) * sentiment
        + weights.get("daily_agreement", 0.08) * daily
        + weights.get("last_flag_quality", 0.05) * last_q
        + weights.get("volume_ratio", 0.06) * volume
        + weights.get("atr_ratio", 0.04) * atr
        + weights.get("time_decay", 0.02) * time_decay
    )

    # Mapear weighted_sum ([-1, 1] aprox) a probabilidad [0.5, 0.95]
    # weighted_sum positivo aumenta probabilidad, negativo la reduce
    probability = 0.5 + weighted_sum * 0.45  # mapea [-1,1] a [0.05, 0.95] centrado en 0.5
    probability = max(0.5, min(0.95, probability))

    weighted_components = {
        "forming_quality": weights.get("forming_quality", 0.35) * quality,
        "momentum": weights.get("momentum", 0.20) * momentum,
        "sentiment_alignment": weights.get("sentiment_alignment", 0.20) * sentiment,
        "daily_agreement": weights.get("daily_agreement", 0.08) * daily,
        "last_flag_quality": weights.get("last_flag_quality", 0.05) * last_q,
        "volume_ratio": weights.get("volume_ratio", 0.06) * volume,
        "atr_ratio": weights.get("atr_ratio", 0.04) * atr,
        "time_decay": weights.get("time_decay", 0.02) * time_decay,
    }

    return probability, weighted_components


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, value))


# Alias para importación limpia desde live.py
recalibrate = recalibrate_weights