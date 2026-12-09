"""Configuración de resoluciones que se puede cambiar en caliente desde la interfaz.

- ``flags_resolution``: resolución principal (gráfico, banderas y predicción del panel).
- ``trade_resolutions``: resoluciones en las que opera el bot. Con varias activas el bot
  opera en todas a la vez y aprende por separado en cada una, para poder compararlas.

Los cambios se guardan en la tabla ``app_meta`` (sobreviven a reinicios y mandan sobre el
.env) y se aplican sobre el objeto ``settings`` en memoria.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from ..capital.client import RESOLUTION_SECONDS
from ..config import RESOLUTIONS, settings
from ..db import AppMeta

MAIN_KEY = "cfg_main_resolution"
TRADE_KEY = "cfg_trade_resolutions"
ENABLED_KEY = "cfg_trading_enabled"
INTERVAL_KEY = "cfg_trading_interval_seconds"
MODE_KEY = "cfg_trading_mode"

# Revisión alineada a la vela de 1m: corre en los segundos :N, :2N, ..., :00.
MIN_INTERVAL_SECONDS = 5
MAX_INTERVAL_SECONDS = 60
DEFAULT_INTERVAL_SECONDS = 30

# Umbrales que se pueden ajustar en caliente (defaults = configuración actual).
THRESHOLD_SPECS: dict[str, tuple[type, float, float]] = {
    "signal_max_age_bars": (int, 1, 50),
    "min_flag_quality": (float, 0.0, 1.0),
    "min_reward_risk": (float, 0.1, 10.0),
    "min_expected_r": (float, -10.0, 10.0),
    "explore_rate": (float, 0.0, 1.0),
    "risk_per_trade_pct": (float, 0.01, 100.0),
    "max_open_trades": (int, 1, 100),
    "max_daily_loss_pct": (float, 0.1, 100.0),
    "max_notional_pct": (float, 1.0, 100.0),
    "max_hold_bars": (int, 1, 10000),
}
THRESHOLD_PREFIX = "cfg_thr_"


def available() -> list[dict]:
    return [
        {"key": key, "label": label, "seconds": RESOLUTION_SECONDS[key]}
        for key, label in RESOLUTIONS.items()
    ]


def label(resolution: str) -> str:
    return RESOLUTIONS.get(resolution, resolution)


def all_resolutions() -> list[str]:
    """Todas las resoluciones cuyas velas hay que descargar en cada refresco."""
    return list(
        dict.fromkeys(
            [settings.flags_resolution, *settings.trade_resolution_list, settings.daily_resolution]
        )
    )


def trading_mode() -> str:
    return settings.trading_mode.lower()


def set_trading_mode(db: Session, mode: str) -> str:
    value = (mode or "").strip().lower()
    if value not in ("paper", "demo"):
        raise ValueError("El modo debe ser 'paper' o 'demo'")
    settings.trading_mode = value
    _set(db, MODE_KEY, value)
    db.commit()
    return value


def clamp_interval(seconds: int) -> int:
    return max(MIN_INTERVAL_SECONDS, min(MAX_INTERVAL_SECONDS, int(seconds)))


def trading_interval_seconds() -> int:
    """Cadencia del ciclo automático del bot (mientras haya supervisión)."""
    return clamp_interval(settings.trading_interval_seconds)


def supervisor_ttl_seconds() -> int:
    """Tiempo máximo sin heartbeat del frontend antes de bloquear el bot."""
    # Con cadencia alineada a 1m hay como mucho ~60s entre ejecuciones + margen.
    interval = trading_interval_seconds()
    return max(90, 60 + interval)


def set_trading_interval(db: Session, seconds: int) -> int:
    value = clamp_interval(seconds)
    settings.trading_interval_seconds = value
    _set(db, INTERVAL_KEY, str(value))
    db.commit()
    return value


def thresholds() -> dict:
    """Valores efectivos de los umbrales de decisión/riesgo."""
    return {name: getattr(settings, name) for name in THRESHOLD_SPECS}


def set_thresholds(db: Session, updates: dict) -> dict:
    """Valida y aplica umbrales. Lanza ValueError si alguno está fuera de rango."""
    clean: dict[str, float] = {}
    for name, raw in updates.items():
        if name not in THRESHOLD_SPECS:
            raise ValueError(f"Umbral desconocido: {name}")
        kind, low, high = THRESHOLD_SPECS[name]
        try:
            value = kind(raw)  # type: ignore[call-arg]
        except (TypeError, ValueError):
            raise ValueError(f"Valor no válido para {name}: {raw!r}") from None
        if value < low or value > high:
            raise ValueError(f"{name} debe estar entre {low} y {high}")
        clean[name] = value
    for name, value in clean.items():
        setattr(settings, name, value)
        _set(db, f"{THRESHOLD_PREFIX}{name}", str(value))
    db.commit()
    return thresholds()


def _load_thresholds(db: Session) -> None:
    for name, (kind, _low, _high) in THRESHOLD_SPECS.items():
        row = db.get(AppMeta, f"{THRESHOLD_PREFIX}{name}")
        if row is None:
            continue
        try:
            setattr(settings, name, kind(row.value))
        except (TypeError, ValueError):
            pass


def effective_refresh_seconds() -> int:
    """Intervalo del refresco automático.

    Con el bot activo no tiene sentido refrescar más despacio que la vela más corta
    en la que opera: la ruptura caducaría (SIGNAL_MAX_AGE_BARS) antes de verla.
    """
    base = max(30, int(settings.refresh_interval_seconds))
    if not settings.trading_enabled:
        return base
    shortest = min(RESOLUTION_SECONDS.get(r, 900) for r in settings.trade_resolution_list)
    return max(30, min(base, shortest))


def load(db: Session) -> None:
    """Aplica al arrancar lo que el usuario guardó desde la interfaz."""
    main = db.get(AppMeta, MAIN_KEY)
    if main is not None and main.value in RESOLUTIONS:
        settings.flags_resolution = main.value
    trade = db.get(AppMeta, TRADE_KEY)
    if trade is not None:
        items = [x for x in trade.value.split(",") if x in RESOLUTIONS]
        if items:
            settings.trade_resolutions = ",".join(dict.fromkeys(items))
    enabled = db.get(AppMeta, ENABLED_KEY)
    if enabled is not None:
        settings.trading_enabled = enabled.value == "1"
    mode = db.get(AppMeta, MODE_KEY)
    if mode is not None and mode.value in ("paper", "demo"):
        settings.trading_mode = mode.value
    interval = db.get(AppMeta, INTERVAL_KEY)
    if interval is not None:
        try:
            settings.trading_interval_seconds = clamp_interval(int(interval.value))
        except (TypeError, ValueError):
            pass
    _load_thresholds(db)


def save(db: Session, main: str | None = None, trading: list[str] | None = None) -> None:
    """Valida, guarda y aplica. Lanza ValueError con un mensaje claro si algo no vale."""
    if main is not None:
        main = main.strip().upper()
        if main not in RESOLUTIONS:
            raise ValueError(f"Resolución no válida: {main}")
    clean: list[str] | None = None
    if trading is not None:
        clean = list(dict.fromkeys(x.strip().upper() for x in trading if x.strip()))
        bad = [x for x in clean if x not in RESOLUTIONS]
        if bad:
            raise ValueError(f"Resolución no válida: {', '.join(bad)}")
        if not clean:
            raise ValueError("Elige al menos una resolución para el bot")

    if main is not None and clean is None and not settings.trade_resolutions.strip():
        clean = list(settings.trade_resolution_list)

    if main is not None:
        _set(db, MAIN_KEY, main)
        settings.flags_resolution = main
    if clean is not None:
        value = ",".join(clean)
        _set(db, TRADE_KEY, value)
        settings.trade_resolutions = value
    db.commit()


def set_trading_enabled(db: Session, enabled: bool) -> bool:
    settings.trading_enabled = bool(enabled)
    _set(db, ENABLED_KEY, "1" if settings.trading_enabled else "0")
    db.commit()
    return settings.trading_enabled


def _set(db: Session, key: str, value: str) -> None:
    row = db.get(AppMeta, key)
    if row is None:
        db.add(AppMeta(key=key, value=value))
    else:
        row.value = value
