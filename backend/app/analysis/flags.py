"""Deterministic bull/bear flag pattern detector.

A *flag* is modelled as three deterministic stages:

1. Pole   - a strong, consistent directional move of several candles.
2. Flag   - a tight consolidation after the pole with a shallow retracement
            and (usually) contracting volume.
3. Breakout - a close beyond the flag channel in the pole direction on
            above-average volume. Without it the flag is "forming".

The detector is fully deterministic: same candles produce the same flags.
"""

from __future__ import annotations

import time
from typing import Any

from .indicators import atr_series, average

Candle = dict[str, Any]


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def detect_flags(
    candles: list[Candle],
    resolution: str,
    pole_min_bars: int = 4,
    pole_max_bars: int = 10,
    flag_min_bars: int = 4,
    flag_max_bars: int = 25,
    atr_period: int = 14,
    pole_atr_mult: float = 2.5,
    max_retracement: float = 0.55,
    max_flag_range_ratio: float = 0.55,
    flags_candles_15m: int | None = None,
    flags_candles_daily: int | None = None,
    flags_grace_minutes: int | None = None,
) -> list[dict[str, Any]]:
    """Return detected flags ordered from oldest to newest.

    Parameters
    ----------
    candles : list[Candle]
        Lista de velas ordenadas cronológicamente.
    resolution : str
        Temporalidad ("MINUTE_15", "DAY", etc.).
    pole_min_bars, pole_max_bars : int
        Rango de velas para el polo (4‑10 por defecto).
    flag_min_bars, flag_max_bars : int
        Rango de velas para la bandera (4‑25 por defecto).
    atr_period, pole_atr_mult, max_retracement, max_flag_range_ratio : parámetros técnicos.
    flags_candles_15m : int | None
        Número máximo de velas de 15 min que se consideran para la búsqueda.
        Si es ``None``, se usa el valor por defecto (260).
    flags_candles_daily : int | None
        Idem para velas diarias; si es ``None``, se usa el valor por defecto (160).
    flags_grace_minutes : int | None
        Tiempo (en minutos) sin ruptura después del cual la bandera se considera expirada.
        Si es ``None``, no se aplica expirado.
    """
    n = len(candles)
    if n < atr_period + pole_min_bars + flag_min_bars:
        return []

    # Effective candle counts per resolution
    if flags_candles_15m is not None:
        cands_15m = flags_candles_15m
    else:
        cands_15m = 260  # default 15‑min candles
    if flags_candles_daily is not None:
        cands_daily = flags_candles_daily
    else:
        cands_daily = 160  # default daily candles

    atrs = atr_series(candles, atr_period)
    flags: list[dict[str, Any]] = []

    i = atr_period
    while i <= n - (pole_min_bars + flag_min_bars):
        best: dict[str, Any] | None = None

        # Longitud máxima permitida según resolución
        max_len_15m = min(pole_max_bars, cands_15m) if resolution == "MINUTE_15" else pole_max_bars
        max_len_daily = min(pole_max_bars, cands_daily) if resolution == "DAY" else pole_max_bars
        max_len = max_len_15m if resolution == "MINUTE_15" else max_len_daily

        for length in range(pole_min_bars, min(max_len + 1, n - i + 1)):
            end = i + length
            if end > n:
                break
            segment = candles[i:end]
            move = float(segment[-1]["close"]) - float(segment[0]["open"])
            atr_ref = average([atrs[k] for k in range(i, end)])
            if atr_ref <= 0:
                continue

            ups = sum(1 for c in segment if float(c["close"]) >= float(c["open"]))
            downs = length - ups

            if move > 0 and move >= pole_atr_mult * atr_ref and ups / length >= 0.6:
                direction = "bull"
            elif move < 0 and -move >= pole_atr_mult * atr_ref and downs / length >= 0.6:
                direction = "bear"
            else:
                continue

            consistency = (ups if direction == "bull" else downs) / length
            score = (abs(move) / atr_ref) * consistency
            if best is None or score > best["score"]:
                best = {
                    "start": i,
                    "end": end,
                    "direction": direction,
                    "height": abs(move),
                    "atr": atr_ref,
                    "consistency": consistency,
                    "score": score,
                }

        if best is None:
            i += 1
            continue

        pole_start = best["start"]
        pole_end = best["end"]  # exclusive
        direction = best["direction"]
        height = best["height"]
        pole_end_close = float(candles[pole_end - 1]["close"])
        pole_volumes = [float(c["volume"]) for c in candles[pole_start:pole_end]]
        avg_vol = average(pole_volumes, default=1.0) or 1.0

        seg_hi: float | None = None
        seg_lo: float | None = None
        flag_end: int | None = None
        breakout: int | None = None

        # Longitud máxima de la bandera según resolución
        max_flag_len_15m = min(flag_max_bars, cands_15m) if resolution == "MINUTE_15" else flag_max_bars
        max_flag_len_daily = min(flag_max_bars, cands_daily) if resolution == "DAY" else flag_max_bars
        max_flag_len = max_flag_len_15m if resolution == "MINUTE_15" else max_flag_len_daily

        for k in range(pole_end, min(n, pole_end + max_flag_len + 1)):
            candle = candles[k]

            if flag_end is not None:
                volume = float(candle.get("volume") or 0.0)
                volume_ok = volume <= 0 or volume >= 0.6 * avg_vol
                if direction == "bull" and float(candle["close"]) > seg_hi and volume_ok:
                    breakout = k
                    break
                if direction == "bear" and float(candle["close"]) < seg_lo and volume_ok:
                    breakout = k
                    break

            new_hi = float(candle["high"]) if seg_hi is None else max(seg_hi, float(candle["high"]))
            new_lo = float(candle["low"]) if seg_lo is None else min(seg_lo, float(candle["low"]))
            flag_range = new_hi - new_lo
            if flag_range > max_flag_range_ratio * height:
                break

            if direction == "bull":
                retrace = (pole_end_close - new_lo) / height
            else:
                retrace = (new_hi - pole_end_close) / height
            if retrace < -0.15 or retrace > max_retracement:
                break

            seg_hi, seg_lo = new_hi, new_lo
            flag_end = k

        bars = (flag_end - pole_end + 1) if flag_end is not None else 0
        if flag_end is None or seg_hi is None or seg_lo is None or bars < flag_min_bars:
            i = pole_end + 1
            continue

        flag_range = seg_hi - seg_lo
        if direction == "bull":
            retrace = (pole_end_close - seg_lo) / height
        else:
            retrace = (seg_hi - pole_end_close) / height

        tightness = 1 - min(1.0, flag_range / (max_flag_range_ratio * height))
        retrace_score = 1 - min(1.0, abs(retrace) / max_retracement)
        pole_score = min(1.0, (height / best["atr"]) / (pole_atr_mult * 2))
        bars_score = min(1.0, bars / flag_max_bars)
        quality = _clamp(
            0.35 * tightness + 0.25 * retrace_score + 0.25 * pole_score + 0.15 * bars_score,
            0.0,
            1.0,
        )

        status = "completed" if breakout is not None else "forming"

        # Grace period: if the flag has no breakout and its end time is older than
        # flags_grace_minutes, treat it as "completed" (or "expired")
        if flags_grace_minutes is not None and breakout is None:
            flag_end_ts = int(candles[flag_end]["ts"]) if flag_end is not None else 0
            now_minutes = (int(time.time()) // 60)  # minutes since epoch
            flag_age_minutes = (now_minutes - flag_end_ts // 60) if flag_end_ts else 0
            if flag_age_minutes > flags_grace_minutes:
                status = "completed"  # or "expired" – here we treat it as completed

        target: float | None = None
        stop: float | None = None
        if breakout is not None:
            breakout_close = float(candles[breakout]["close"])
            if direction == "bull":
                target, stop = breakout_close + height, seg_lo
            else:
                target, stop = breakout_close - height, seg_hi

        flags.append(
            {
                "resolution": resolution,
                "direction": direction,
                "status": status,
                "pole_start_ts": int(candles[pole_start]["ts"]),
                "pole_end_ts": int(candles[pole_end - 1]["ts"]),
                "flag_start_ts": int(candles[pole_end]["ts"]),
                "flag_end_ts": int(candles[flag_end]["ts"]) if flag_end is not None else None,
                "breakout_ts": int(candles[breakout]["ts"]) if breakout is not None else None,
                "pole_height": height,
                "flag_range": flag_range,
                "retracement": retrace,
                "quality": round(quality, 4),
                "target": target,
                "stop": stop,
            }
        )

        i = (breakout + 1) if breakout is not None else (flag_end + 1)

    return flags
