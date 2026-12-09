import time

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.db import AppMeta, Base, Trade
from app.trading import engine, runtime_config


def make_session():
    db_engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=db_engine)
    return sessionmaker(bind=db_engine, autoflush=False, expire_on_commit=False)()


# --------------------------------------------------------------------------- #
# Supervisión por heartbeat
# --------------------------------------------------------------------------- #
def test_supervisor_heartbeat_is_informative(monkeypatch):
    monkeypatch.setattr(engine, "_last_heartbeat_at", None)
    assert engine.supervisor_status()["connected"] is False

    status = engine.record_heartbeat()
    assert status["connected"] is True
    assert status["required"] is False

    monkeypatch.setattr(engine, "_last_heartbeat_at", time.time() - 10000)
    assert engine.supervisor_status()["connected"] is False
    assert engine.supervisor_alive() is True


async def test_run_cycle_runs_without_supervisor(monkeypatch):
    monkeypatch.setattr(settings, "trading_enabled", True)
    monkeypatch.setattr(settings, "trading_mode", "paper")
    monkeypatch.setattr(engine, "_last_heartbeat_at", None)
    db = make_session()
    try:
        result = await engine.run_cycle(db)
    finally:
        db.close()
    assert result == {"enabled": True, "mode": "paper", "closed": 0, "opened": 0}


# --------------------------------------------------------------------------- #
# Balance paper ajustable
# --------------------------------------------------------------------------- #
def test_paper_balance_can_be_set_and_reset(monkeypatch):
    monkeypatch.setattr(settings, "paper_start_balance", 10000.0)
    db = make_session()
    try:
        db.add(Trade(signal_key="k", instrument_id=1, epic="AAPL", direction="buy",
                     mode="paper", resolution="MINUTE_15", status="closed", size=1,
                     entry_price=100, stop=90, target=120, opened_at=0, pnl=500.0))
        db.commit()
        # start 10000 + 500 de P/L
        assert engine._paper_balance(db) == pytest.approx(10500.0)

        engine.set_paper_balance(db, 20000.0)
        assert engine._paper_balance(db) == pytest.approx(20000.0)

        engine.reset_paper_balance(db)
        assert engine._paper_balance(db) == pytest.approx(10000.0)
    finally:
        db.close()


# --------------------------------------------------------------------------- #
# Configuración en caliente
# --------------------------------------------------------------------------- #
def test_interval_and_thresholds_persist(monkeypatch):
    monkeypatch.setattr(settings, "trading_interval_seconds", 30)
    db = make_session()
    try:
        value = runtime_config.set_trading_interval(db, 5)
        assert value == runtime_config.MIN_INTERVAL_SECONDS
        assert db.get(AppMeta, runtime_config.INTERVAL_KEY).value == str(value)

        updated = runtime_config.set_thresholds(db, {"min_reward_risk": 1.5})
        assert updated["min_reward_risk"] == 1.5
        assert settings.min_reward_risk == 1.5

        with pytest.raises(ValueError):
            runtime_config.set_thresholds(db, {"min_flag_quality": 5})
        with pytest.raises(ValueError):
            runtime_config.set_thresholds(db, {"desconocido": 1})
    finally:
        db.close()


def test_trading_mode_runtime(monkeypatch):
    monkeypatch.setattr(settings, "trading_mode", "paper")
    db = make_session()
    try:
        assert runtime_config.set_trading_mode(db, "demo") == "demo"
        assert settings.trading_mode == "demo"
        assert db.get(AppMeta, runtime_config.MODE_KEY).value == "demo"
        with pytest.raises(ValueError):
            runtime_config.set_trading_mode(db, "live")
    finally:
        db.close()
