"""Aprendizaje a partir de operaciones cerradas.

Modelo: regresión logística pequeña que estima P(ganar) de una operación a
partir de unas pocas características de la señal. Es transparente (se pueden
ver los pesos) y determinista (mismas operaciones -> mismos pesos).

Con pocas operaciones un modelo así se sobreajusta con facilidad, por eso:

- Los pesos se "encogen" hacia un prior conservador (L2). Con pocos datos el
  modelo casi no se mueve; solo se aleja del prior cuando hay evidencia.
- No se usa para filtrar hasta tener ``min_trades_to_learn`` operaciones.
- El motor sigue tomando una fracción de señales rechazadas (exploración)
  para que el modelo vea también casos que habría descartado.

Hay UN modelo por resolución (1m, 5m, 15m...): lo que funciona en velas de 5 minutos
no tiene por qué funcionar en velas de 1 hora, y así se pueden comparar sin mezclarlos.
"""

from __future__ import annotations

import json
import math
import time
from typing import Any

from sqlalchemy.orm import Session

from ..config import settings
from ..db import AppMeta, Trade

FEATURE_NAMES = [
    "bias",
    "quality",       # calidad de la bandera (centrada en 0.5)
    "reward_risk",   # ganancia/riesgo hasta el objetivo (acotado)
    "momentum",      # secuencia reciente de banderas a favor de la operación
    "sentiment",     # noticias a favor de la operación
    "daily_agree",   # tendencia diaria a favor (+1) o en contra (-1)
    "pred_agree",    # el predictor coincide (+1) o no (-1) con la operación
    "pred_conf",     # confianza del predictor (signo según coincidencia)
]

PRIOR_WIN_RATE = 0.45
L2 = 3.0
STATE_KEY = "learner"  # prefijo: la clave real es "learner:<RESOLUCION>"


def state_key(resolution: str | None = None) -> str:
    return f"{STATE_KEY}:{resolution or settings.flags_resolution}"


def _sigmoid(z: float) -> float:
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    e = math.exp(z)
    return e / (1.0 + e)


def prior_weights() -> list[float]:
    p = PRIOR_WIN_RATE
    weights = [0.0] * len(FEATURE_NAMES)
    weights[0] = math.log(p / (1.0 - p))
    return weights


def build_features(
    quality: float,
    reward_risk: float,
    direction: str,
    prediction: dict[str, Any] | None,
) -> dict[str, float]:
    """Características de una señal. ``direction`` es buy | sell."""
    sign = 1.0 if direction == "buy" else -1.0
    comps = (prediction or {}).get("components") or {}
    pred_dir = (prediction or {}).get("direction")
    pred_prob = float((prediction or {}).get("probability") or 0.5)
    pred_sign = 0.0
    if pred_dir == "bull":
        pred_sign = 1.0
    elif pred_dir == "bear":
        pred_sign = -1.0
    pred_agree = pred_sign * sign  # +1, -1 o 0 (sin predicción)

    return {
        "bias": 1.0,
        "quality": round(float(quality) - 0.5, 4),
        "reward_risk": round((min(max(float(reward_risk), 0.0), 4.0) - 2.0) / 2.0, 4),
        "momentum": round(float(comps.get("momentum", 0.0)) * sign, 4),
        "sentiment": round(float(comps.get("sentiment", 0.0)) * sign, 4),
        # daily_agreement del predictor está medido contra SU dirección;
        # se reexpresa contra la dirección de la operación.
        "daily_agree": round(float(comps.get("daily_agreement", 0.0)) * pred_agree, 4),
        "pred_agree": pred_agree,
        "pred_conf": round((pred_prob - 0.5) * pred_agree, 4),
    }


def vectorize(features: dict[str, float]) -> list[float]:
    return [float(features.get(name, 0.0)) for name in FEATURE_NAMES]


def predict_win_probability(weights: list[float], features: dict[str, float]) -> float:
    x = vectorize(features)
    z = sum(w * xi for w, xi in zip(weights, x))
    return _sigmoid(z)


def fit(
    samples: list[tuple[list[float], int]],
    prior: list[float] | None = None,
    l2: float = L2,
    iterations: int = 400,
) -> list[float]:
    """Descenso de gradiente por lotes con L2 hacia el prior (determinista)."""
    prior = prior or prior_weights()
    weights = list(prior)
    n = len(samples)
    if n == 0:
        return weights
    dims = len(weights)
    lr = 1.0 / (0.25 * n * dims + l2)
    for _ in range(iterations):
        grad = [l2 * (w - p0) for w, p0 in zip(weights, prior)]
        for x, y in samples:
            err = _sigmoid(sum(w * xi for w, xi in zip(weights, x))) - y
            for j in range(dims):
                grad[j] += err * x[j]
        weights = [w - lr * g for w, g in zip(weights, grad)]
    return weights


# --------------------------------------------------------------------------- #
# Persistencia
# --------------------------------------------------------------------------- #
def _empty_state() -> dict[str, Any]:
    return {"weights": prior_weights(), "n": 0, "wins": 0, "updated_at": None}


def load_state(db: Session, resolution: str | None = None) -> dict[str, Any]:
    resolution = resolution or settings.flags_resolution
    row = db.get(AppMeta, state_key(resolution))
    if row is not None:
        try:
            state = json.loads(row.value)
            if len(state.get("weights", [])) == len(FEATURE_NAMES):
                return state
        except (json.JSONDecodeError, TypeError):
            pass
        return _empty_state()
    # Sin modelo guardado: si ya hay operaciones cerradas en esta resolución
    # (p. ej. bases de datos de versiones anteriores) se reconstruye a partir de ellas.
    if db.query(Trade).filter_by(status="closed", resolution=resolution).first() is not None:
        return retrain(db, resolution)
    return _empty_state()


def _save_state(db: Session, state: dict[str, Any], resolution: str) -> None:
    key = state_key(resolution)
    row = db.get(AppMeta, key)
    payload = json.dumps(state)
    if row is None:
        db.add(AppMeta(key=key, value=payload))
    else:
        row.value = payload
    db.commit()


def retrain(db: Session, resolution: str | None = None) -> dict[str, Any]:
    """Reajusta el modelo de una resolución con TODAS sus operaciones cerradas."""
    resolution = resolution or settings.flags_resolution
    closed = (
        db.query(Trade)
        .filter_by(status="closed", resolution=resolution)
        .order_by(Trade.id.asc())
        .all()
    )
    samples: list[tuple[list[float], int]] = []
    wins = 0
    for trade in closed:
        if trade.r_multiple is None:
            continue
        try:
            features = json.loads(trade.features or "{}")
        except json.JSONDecodeError:
            continue
        if not features:
            continue
        label = 1 if trade.r_multiple > 0 else 0
        wins += label
        samples.append((vectorize(features), label))

    state = {
        "weights": [round(w, 6) for w in fit(samples)],
        "n": len(samples),
        "wins": wins,
        "updated_at": int(time.time()),
    }
    _save_state(db, state, resolution)
    return state


def describe(state: dict[str, Any], min_trades: int) -> dict[str, Any]:
    n = int(state.get("n", 0))
    return {
        "phase": "aprendido" if n >= min_trades else "explorando",
        "samples": n,
        "min_trades_to_learn": min_trades,
        "weights": {
            name: round(float(w), 3) for name, w in zip(FEATURE_NAMES, state["weights"])
        },
        "updated_at": state.get("updated_at"),
    }
