"""Deterministic next-flag prediction with learning feedback.

The engine estimates P(win) from flag features using adaptive weights that are
recalibrated from historical outcomes. Everything is deterministic: same
history → same weights. No LLM, no randomness.

Weights are recalibrated from historical outcomes via feedback.py.
"""

from __future__ import annotations

import logging

from typing import Any

from .feedback import compute_adaptive_probability
from .indicators import atr_series, average

logger = logging.getLogger(__name__)


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, value))


def _weighted_momentum(flags: list[dict[str, Any]], decay: float = 0.7) -> float:
    if not flags:
        return 0.0
    total = 0.0
    weight_sum = 0.0
    weight = 1.0
    for flag in reversed(flags):
        sign = 1.0 if flag["direction"] == "bull" else -1.0
        total += sign * weight
        weight_sum += weight
        weight *= decay
    return total / weight_sum if weight_sum else 0.0


def _continuation_rate(flags: list[dict[str, Any]]) -> float:
    if len(flags) < 2:
        return 0.5
    same = sum(
        1 for prev, cur in zip(flags[:-1], flags[1:]) if prev["direction"] == cur["direction"]
    )
    return same / (len(flags) - 1)


def _latest_forming(flags: list[dict[str, Any]]) -> dict[str, Any] | None:
    for flag in reversed(flags):
        if flag.get("status") == "forming":
            return flag
    return None


def _latest_completed(flags: list[dict[str, Any]]) -> dict[str, Any] | None:
    for flag in reversed(flags):
        if flag.get("status") == "completed":
            return flag
    return None


def _compute_volume_ratio_safe(
    candles: list[dict[str, Any]], pole_start: int, pole_end: int
) -> float:
    """Volume of the last candle vs average volume during the pole.
    Safe when candles are actually flag dicts (no volume key)."""
    if not candles:
        return 0.5
    try:
        pole_volumes = [float(c.get("volume", 0.0)) for c in candles[pole_start:pole_end]]
    except (TypeError, ValueError, KeyError):
        return 0.5
    avg_vol = sum(pole_volumes) / len(pole_volumes) if pole_volumes else 0.0
    last_vol = float(candles[-1].get("volume", 0.0))
    if avg_vol <= 0:
        return 0.5
    ratio = last_vol / avg_vol
    return _clamp01(ratio / 2.0)  # normalize: 2x avg = 1.0


def _compute_atr_ratio_safe(candles: list[dict[str, Any]], atr_period: int = 14) -> float:
    """Current ATR vs average ATR over the series (volatility expansion).
    Safe when candles are actually flag dicts (no high/low/close)."""
    if len(candles) < atr_period + 1:
        return 0.5
    try:
        atrs = atr_series(candles, atr_period)
    except (TypeError, ValueError, KeyError):
        return 0.5
    if not atrs:
        return 0.5
    avg_atr = sum(atrs) / len(atrs)
    if avg_atr <= 0:
        return 0.5
    current_atr = atrs[-1]
    ratio = current_atr / avg_atr
    return _clamp01(ratio / 2.0)


def _compute_time_decay(flag: dict[str, Any], now_ts: int) -> float:
    """How stale the forming flag is. Newer = less negative (closer to 0)."""
    flag_end = flag.get("flag_end_ts")
    if flag_end is None:
        return -1.0
    age_minutes = (now_ts - flag_end) / 60.0
    # Age in hours, decay linearly: 0h = 0.0, 24h = -1.0
    hours = age_minutes / 60.0
    return _clamp01(1.0 - hours / 24.0) * 2.0 - 1.0  # map to [-1, 1]


def predict_next_candle(candles: list[dict[str, Any]] | None = None, lookback: int = 12) -> dict[str, Any]:
    """Predice dirección de la PRÓXIMA VELA (no la figura) con una heurística determinista."""
    series = list(candles or [])
    if len(series) < 3:
        return {
            "direction": "bull",
            "probability": 0.5,
            "rationale": "Sin velas suficientes para estimar la próxima vela.",
            "components": {"basis": "insufficient_data", "candles": len(series)},
        }

    recent = series[-max(3, lookback):]
    closes = [float(c["close"]) for c in recent]
    opens = [float(c["open"]) for c in recent]
    highs = [float(c["high"]) for c in recent]
    lows = [float(c["low"]) for c in recent]
    last = recent[-1]
    last_close = closes[-1]
    last_open = opens[-1]

    # Momentum: retorno de la ventana normalizado por rango medio.
    ranges = [max(h - l, 1e-9) for h, l in zip(highs, lows)]
    avg_range = sum(ranges) / len(ranges)
    window_ret = (closes[-1] - closes[0]) / max(avg_range, 1e-9)
    mom = _clamp(window_ret / 3.0, -1.0, 1.0)

    # Sesgo de las últimas 3 velas (cuerpo).
    tail = recent[-3:]
    body_bias = sum((1.0 if float(c["close"]) >= float(c["open"]) else -1.0) for c in tail) / len(tail)

    # Última vela.
    last_body = (last_close - last_open) / max(float(last["high"]) - float(last["low"]), 1e-9)
    last_body = _clamp(last_body, -1.0, 1.0)

    score = 0.55 * mom + 0.30 * body_bias + 0.15 * last_body
    if abs(score) < 0.02:
        score = 0.02 if last_close >= last_open else -0.02
    direction = "bull" if score >= 0 else "bear"

    strength = min(1.0, abs(score))
    probability = _clamp(0.52 + 0.33 * strength, 0.52, 0.9)

    rationale = (
        f"Momentum de ventana {mom:+.2f}; sesgo últimas 3 velas {body_bias:+.2f}; "
        f"cuerpo última vela {last_body:+.2f} -> próxima vela {direction}"
    )
    return {
        "direction": direction,
        "probability": round(probability, 4),
        "rationale": rationale,
        "components": {
            "basis": "next_candle",
            "momentum": round(mom, 3),
            "body_bias_3": round(body_bias, 3),
            "last_body": round(last_body, 3),
            "window": len(recent),
        },
    }


def predict_next_flag(
    flags_15m: list[dict[str, Any]] | None = None,
    flags_daily: list[dict[str, Any]] | None = None,
    news_sentiment: float = 0.0,
    lookback: int = 5,
    *,
    candles_15m: list[dict[str, Any]] | None = None,
    now_ts: int | None = None,
    persist: bool = False,
    db=None,
    instrument_id: int | None = None,
    resolution: str | None = None,
    price_at_prediction: float | None = None,
) -> dict[str, Any]:
    """
    Detect next flag direction and probability.

    Backward compatible with the original signature:
    (flags_15m, flags_daily, news_sentiment, lookback).
    """
    import time as _time

    if now_ts is None:
        now_ts = int(_time.time())

    flags_15m = list(flags_15m or [])
    flags_daily = list(flags_daily or [])
    candles_15m = list(candles_15m or [])

    recent = flags_15m[-lookback:]
    last = flags_15m[-1] if flags_15m else None
    last_daily = flags_daily[-1] if flags_daily else None

    forming = _latest_forming(flags_15m) or _latest_forming(flags_daily)
    components: dict[str, Any] = {}

    # --- Determine direction ---
    if forming is not None:
        direction = forming["direction"]
        base = 0.5 + 0.35 * float(forming.get("quality", 0.0))
        components["basis"] = "forming_flag"
        components["forming_quality"] = round(float(forming.get("quality", 0.0)), 3)
        components["forming_resolution"] = forming.get("resolution")
        momentum = _weighted_momentum(recent)
    else:
        momentum = _weighted_momentum(recent)
        if abs(momentum) < 0.1 and last is not None:
            momentum = 1.0 if last["direction"] == "bull" else -1.0
        direction = "bull" if momentum >= 0 else "bear"
        continuation = _continuation_rate(recent)
        base = 0.5 + 0.30 * abs(momentum) + 0.10 * (continuation - 0.5)
        components["basis"] = "sequence"
        components["momentum"] = round(momentum, 3)
        components["continuation_rate"] = round(continuation, 3)

    direction_sign = 1.0 if direction == "bull" else -1.0

    # --- Features ---
    sentiment_alignment = direction_sign * float(news_sentiment)

    daily_agreement = 0.0
    if last_daily is not None:
        daily_sign = 1.0 if last_daily["direction"] == "bull" else -1.0
        daily_agreement = 1.0 if daily_sign == direction_sign else -1.0

    last_quality = float(last["quality"]) if last else 0.0
    volume_ratio = _compute_volume_ratio_safe(candles_15m, 0, len(candles_15m))
    atr_ratio = _compute_atr_ratio_safe(candles_15m)
    time_decay = _compute_time_decay(forming or last or {}, now_ts)

    # Keep explicit base score for transparency/backward-compatible component shape.
    score = base
    score += 0.10 * sentiment_alignment
    score += 0.08 * daily_agreement
    score += 0.05 * (last_quality - 0.5)
    base_probability = _clamp(score, 0.5, 0.95)

    state = {
        "quality": float(forming["quality"]) if forming else 0.5,
        "momentum": momentum,
        "sentiment_alignment": sentiment_alignment,
        "daily_agreement": daily_agreement,
        "last_flag_quality": last_quality,
        "volume_ratio": volume_ratio,
        "atr_ratio": atr_ratio,
        "time_decay": time_decay,
    }
    adaptive_probability, weighted_components = compute_adaptive_probability(state)
    probability = _clamp((0.7 * base_probability) + (0.3 * adaptive_probability), 0.5, 0.95)

    components.update(
        {
            "direction": direction,
            "momentum": round(momentum, 3),
            "sentiment": round(float(news_sentiment), 3),
            "sentiment_alignment": round(sentiment_alignment, 3),
            "daily_agreement": daily_agreement,
            "last_flag_quality": round(last_quality, 3),
            "last_flag_direction": last["direction"] if last else None,
            "volume_ratio": round(volume_ratio, 3),
            "atr_ratio": round(atr_ratio, 3),
            "time_decay": round(time_decay, 3),
            "base_probability": round(base_probability, 4),
            "adaptive_probability": round(adaptive_probability, 4),
            "weighted_components": {k: round(v, 4) for k, v in weighted_components.items()},
        }
    )

    rationale_parts: list[str] = []
    if forming is not None:
        rationale_parts.append(
            f"Bandera {forming['direction']} en formación (calidad {forming['quality']:.2f})"
        )
    else:
        rationale_parts.append(f"Secuencia reciente con momentum {momentum:+.2f}")
    rationale_parts.append(f"sentimiento de noticias {news_sentiment:+.2f}")
    if last_daily is not None:
        rationale_parts.append(
            "tendencia diaria " + ("a favor" if daily_agreement > 0 else "en contra")
        )
    if volume_ratio > 0.6:
        rationale_parts.append(f"volumen de confirmación {volume_ratio:.2f}")
    if atr_ratio > 0.7:
        rationale_parts.append(f"volatilidad elevada {atr_ratio:.2f}")

    result = {
        "direction": direction,
        "probability": round(probability, 4),
        "rationale": "; ".join(rationale_parts) + f" -> próxima bandera {direction}",
        "components": components,
    }

    if persist and db is not None and instrument_id is not None and price_at_prediction is not None:
        from .feedback import record_prediction

        try:
            record_prediction(
                db=db,
                instrument_id=instrument_id,
                resolution=resolution or (flags_15m[0].get("resolution") if flags_15m else "MINUTE_15"),
                direction=direction,
                probability=probability,
                rationale=result["rationale"],
                components=components,
                price_at_prediction=price_at_prediction,
            )
        except Exception as exc:
            logger = logging.getLogger("moneygame.analysis.predictor")
            logger.warning("Error al registrar predicción (DB locked?): %s", exc)

    return result


def evaluate_outcomes(db, current_prices: dict[str, float]) -> int:
    """Evaluate pending predictions against current prices."""
    from .feedback import evaluate_pending_predictions

    return evaluate_pending_predictions(db, current_prices)


def recalibrate(db) -> dict[str, float]:
    """Recalibrate predictor weights from historical outcomes."""
    from .feedback import recalibrate_weights

    return recalibrate_weights(db)