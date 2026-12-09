"""Calibración por activo para predicción de próxima vela.

Aprende de aciertos/fallos reales por instrumento+resolución.
Determinista y conservador con muestras chicas (evita sobreajuste).
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from ..db import CandlePrediction

MIN_SAMPLES = 12
MIN_DIR_SAMPLES = 6
INVERT_BELOW = 0.42
WEAK_BELOW = 0.52


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def asset_stats(db: Session, *, instrument_id: int, resolution: str) -> dict[str, Any]:
    rows = (
        db.query(CandlePrediction)
        .filter_by(instrument_id=instrument_id, resolution=resolution)
        .filter(CandlePrediction.correct.is_not(None))
        .order_by(CandlePrediction.candle_ts.desc())
        .limit(400)
        .all()
    )
    n = len(rows)
    hits = sum(1 for r in rows if r.correct)
    hit_rate = (hits / n) if n else None

    by_dir: dict[str, dict[str, Any]] = {}
    for d in ("bull", "bear"):
        dr = [r for r in rows if r.direction == d]
        dn = len(dr)
        dh = sum(1 for r in dr if r.correct)
        by_dir[d] = {"n": dn, "hits": dh, "hit_rate": (dh / dn) if dn else None}

    recent = rows[:30]
    rn = len(recent)
    recent_hit_rate = (sum(1 for r in recent if r.correct) / rn) if rn else None

    mode = "insufficient"
    if n >= MIN_SAMPLES and hit_rate is not None:
        if hit_rate < INVERT_BELOW:
            mode = "inverted"
        elif hit_rate < WEAK_BELOW:
            mode = "weak"
        else:
            mode = "normal"

    return {
        "n": n,
        "hits": hits,
        "hit_rate": hit_rate,
        "recent_n": rn,
        "recent_hit_rate": recent_hit_rate,
        "by_direction": by_dir,
        "mode": mode,
    }


def calibrate(prediction: dict[str, Any], model: dict[str, Any] | None) -> dict[str, Any]:
    """Ajusta la predicción usando el historial real del activo (por separado)."""
    if not prediction or not model:
        return prediction

    n = int(model.get("n") or 0)
    hit_rate = model.get("hit_rate")
    recent_rate = model.get("recent_hit_rate")
    recent_n = int(model.get("recent_n") or 0)
    mode = str(model.get("mode") or "insufficient")
    by_dir = model.get("by_direction") or {}

    out = dict(prediction)
    comps = dict(out.get("components") or {})
    comps["asset_model"] = mode
    comps["asset_n"] = n
    comps["asset_hit_rate"] = round(float(hit_rate), 4) if hit_rate is not None else None
    comps["asset_recent_hit_rate"] = round(float(recent_rate), 4) if recent_rate is not None else None

    if n < MIN_SAMPLES or hit_rate is None:
        out["components"] = comps
        out["rationale"] = (out.get("rationale") or "") + f" | modelo {out.get('resolution','')} activo: datos insuficientes ({n}/{MIN_SAMPLES}), sin calibrar."
        return out

    direction = str(prediction.get("direction") or "bull")
    prob = float(prediction.get("probability") or 0.5)
    strength = _clamp((prob - 0.5) / 0.4, 0.0, 1.0)

    # tasa efectiva: mezcla global + reciente (reacciona a fallas nuevas)
    eff_rate = float(hit_rate)
    if recent_rate is not None and recent_n >= 10:
        eff_rate = 0.45 * float(hit_rate) + 0.55 * float(recent_rate)

    # ajuste por dirección (si una dirección falla mucho, se penaliza esa dirección)
    dir_info = by_dir.get(direction) or {}
    dir_n = int(dir_info.get("n") or 0)
    dir_rate = dir_info.get("hit_rate")
    dir_penalty = 0.0
    if dir_rate is not None and dir_n >= MIN_DIR_SAMPLES:
        dir_penalty = _clamp((0.5 - float(dir_rate)) * 0.5, -0.1, 0.2)  # positivo = mala

    adjusted_dir = direction
    adjusted_prob = prob
    note = ""

    if mode == "inverted":
        adjusted_dir = "bear" if direction == "bull" else "bull"
        edge = _clamp(0.5 - eff_rate, 0.0, 0.3)
        adjusted_prob = _clamp(0.52 + edge * 0.9 + strength * 0.08, 0.52, 0.78)
        note = f"modelo por activo INVERTIDO (acierto {eff_rate*100:.0f}% n={n}); señal invertida."
    elif mode == "weak":
        adjusted_prob = _clamp(0.50 + (prob - 0.5) * (0.15 + max(0.0, eff_rate - 0.42) * 0.8), 0.50, 0.58)
        # si además la dirección es mala, empuja a neutro/opuesto suave
        if dir_rate is not None and dir_n >= MIN_DIR_SAMPLES and float(dir_rate) < 0.40:
            adjusted_dir = "bear" if direction == "bull" else "bull"
            adjusted_prob = _clamp(0.51 + (0.45 - float(dir_rate)) * 0.2, 0.51, 0.60)
            note = f"modelo por activo DÉBIL (acierto {eff_rate*100:.0f}% n={n}, dir {direction} {float(dir_rate)*100:.0f}%); invertida por fallo direccional."
        else:
            note = f"modelo por activo DÉBIL (acierto {eff_rate*100:.0f}% n={n}); confianza reducida."
    else:
        reliability = _clamp((eff_rate - 0.5) / 0.2, 0.0, 1.0)
        adjusted_prob = _clamp(0.52 + strength * 0.30 * (0.45 + 0.55 * reliability) - dir_penalty, 0.52, 0.84)
        if adjusted_prob > 0.5 + eff_rate * 0.45:
            adjusted_prob = _clamp(0.5 + eff_rate * 0.35 + strength * 0.1, 0.52, 0.80)
        note = f"modelo por activo calibrado (acierto {eff_rate*100:.0f}% n={n})."
        if dir_rate is not None and dir_n >= MIN_DIR_SAMPLES and float(dir_rate) < 0.45:
            adjusted_prob = _clamp(adjusted_prob - 0.05, 0.50, 0.84)
            note += f" Dir {direction} débil ({float(dir_rate)*100:.0f}%)."

    comps["base_direction"] = direction
    comps["base_probability"] = round(prob, 4)
    comps["asset_eff_hit_rate"] = round(eff_rate, 4)
    out["direction"] = adjusted_dir
    out["probability"] = round(adjusted_prob, 4)
    out["components"] = comps
    base_rationale = out.get("rationale") or ""
    out["rationale"] = f"{base_rationale} | {note}"
    return out
