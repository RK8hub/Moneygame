from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api import router
from .config import settings
from .db import Instrument, SessionLocal, init_db, reset_for_data_source
from .live import LiveEngine
from .scheduler import start_auto_refresh, stop_auto_refresh
from .services import refresh_all
from .trading import api as trading_api
from .trading import engine as trading_engine
from .trading.runtime_config import load as load_runtime_config

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("moneygame")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    db = SessionLocal()
    try:
        if reset_for_data_source(db, settings.data_source):
            logger.warning(
                "Cambio de fuente de datos: se limpiaron los datos anteriores (%s).",
                settings.data_source,
            )
        load_runtime_config(db)
        if settings.startup_refresh or db.query(Instrument).count() == 0:
            logger.info("Refresco inicial (%s)...", settings.data_source)
            try:
                await refresh_all(db)
                logger.info("Refresco inicial completado.")
            except Exception as exc:  # keep the API up even if the source fails
                logger.error("Refresco inicial fallido: %s", exc)
    finally:
        db.close()

    live = LiveEngine()
    app.state.live = live
    await live.start()

    start_auto_refresh()
    trading_engine.start_auto_trader()
    try:
        yield
    finally:
        await trading_engine.stop_auto_trader()
        await stop_auto_refresh()
        await live.stop()


app = FastAPI(title="Moneygame API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(router)
app.include_router(trading_api.router)
