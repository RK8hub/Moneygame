"""Small, dependency-free technical indicators used by the flag detector."""

from __future__ import annotations

from typing import Any

Candle = dict[str, Any]


def true_range(prev_close: float, candle: Candle) -> float:
    high = float(candle["high"])
    low = float(candle["low"])
    return max(high - low, abs(high - prev_close), abs(low - prev_close))


def atr_series(candles: list[Candle], period: int = 14) -> list[float]:
    """Simple moving average of true range, aligned to `candles`."""
    if not candles:
        return []

    trs: list[float] = []
    for i, candle in enumerate(candles):
        if i == 0:
            trs.append(float(candle["high"]) - float(candle["low"]))
        else:
            trs.append(true_range(float(candles[i - 1]["close"]), candle))

    out: list[float] = []
    for i in range(len(candles)):
        start = max(0, i - period + 1)
        window = trs[start : i + 1]
        out.append(sum(window) / len(window))
    return out


def average(values: list[float], default: float = 0.0) -> float:
    return sum(values) / len(values) if values else default
