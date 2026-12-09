"""Background automatic refresh of market data."""

from __future__ import annotations

import asyncio
import logging

from .config import settings
from .db import SessionLocal
from .services import refresh_all

logger = logging.getLogger("moneygame.scheduler")

_task: asyncio.Task[None] | None = None


def start_auto_refresh() -> None:
    global _task
    if not settings.auto_refresh:
        logger.info("Refresco automatico desactivado (AUTO_REFRESH=false)")
        return
    if _task is not None and not _task.done():
        return
    interval = max(30, int(settings.refresh_interval_seconds))
    _task = asyncio.create_task(_loop(), name="moneygame-auto-refresh")
    logger.info("Refresco automatico activo cada %ss", interval)


async def stop_auto_refresh() -> None:
    global _task
    if _task is None:
        return
    _task.cancel()
    try:
        await _task
    except asyncio.CancelledError:
        pass
    finally:
        _task = None


async def _loop() -> None:
    from .trading.runtime_config import effective_refresh_seconds

    while True:
        interval = effective_refresh_seconds()
        await asyncio.sleep(interval)
        db = SessionLocal()
        try:
            result = await refresh_all(db)
            logger.info("Refresco automatico OK: %s", result)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Refresco automatico fallido")
        finally:
            db.close()
