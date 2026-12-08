"""Deterministic next-flag prediction.

No randomness and no LLM is involved. The prediction is a transparent weighted
combination of:

- a forming flag (if one is waiting for breakout),
- the recent direction sequence (momentum + continuation rate),
- the deterministic news sentiment score in [-1, 1],
- agreement between the intraday and daily flags.

Every component is returned so the frontend can explain the number.
"""

from __future__ import annotations

from typing import Any


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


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


def predict_next_flag(
    flags_15m: list[dict[str, Any]],
    flags_daily: list[dict[str, Any]],
    news_sentiment: float = 0.0,
    lookback: int = 5,
) -> dict[str, Any]:
    recent = flags_15m[-lookback:]
    last = flags_15m[-1] if flags_15m else None
    last_daily = flags_daily[-1] if flags_daily else None

    forming = _latest_forming(flags_15m) or _latest_forming(flags_daily)

    components: dict[str, Any] = {}

    if forming is not None:
        direction = forming["direction"]
        base = 0.5 + 0.35 * float(forming["quality"])
        components["basis"] = "forming_flag"
        components["forming_quality"] = round(float(forming["quality"]), 3)
        components["forming_resolution"] = forming["resolution"]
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
    sentiment_alignment = direction_sign * float(news_sentiment)

    daily_agreement = 0.0
    if last_daily is not None:
        daily_sign = 1.0 if last_daily["direction"] == "bull" else -1.0
        daily_agreement = 1.0 if daily_sign == direction_sign else -1.0

    last_quality = float(last["quality"]) if last else 0.0

    score = base
    score += 0.10 * sentiment_alignment
    score += 0.08 * daily_agreement
    score += 0.05 * (last_quality - 0.5)

    probability = _clamp(score, 0.5, 0.95)

    components.update(
        {
            "direction": direction,
            "momentum": round(momentum, 3),
            "sentiment": round(float(news_sentiment), 3),
            "sentiment_alignment": round(sentiment_alignment, 3),
            "daily_agreement": daily_agreement,
            "last_flag_quality": round(last_quality, 3),
            "last_flag_direction": last["direction"] if last else None,
        }
    )

    rationale_parts: list[str] = []
    if forming is not None:
        rationale_parts.append(
            f"Bandera {forming['direction']} en formacion (calidad {forming['quality']:.2f})"
        )
    else:
        rationale_parts.append(f"Secuencia reciente con momentum {momentum:+.2f}")
    rationale_parts.append(f"sentimiento de noticias {news_sentiment:+.2f}")
    if last_daily is not None:
        rationale_parts.append(
            "tendencia diaria " + ("a favor" if daily_agreement > 0 else "en contra")
        )

    return {
        "direction": direction,
        "probability": round(probability, 4),
        "rationale": "; ".join(rationale_parts) + f" -> próxima bandera {direction}",
        "components": components,
    }
