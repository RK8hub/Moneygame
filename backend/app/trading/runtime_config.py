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


def _set(db: Session, key: str, value: str) -> None:
    row = db.get(AppMeta, key)
    if row is None:
        db.add(AppMeta(key=key, value=value))
    else:
        row.value = value
