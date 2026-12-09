"""Motor de trading: señales -> operaciones -> resultados -> aprendizaje.

Seguridad (por diseño):
- Apagado por defecto (TRADING_ENABLED=false).
- Modo ``paper`` simula operaciones; no toca tu cuenta.
- Modo ``demo`` envía órdenes reales, pero SOLO a la cuenta DEMO de Capital.com:
  si CAPITAL_BASE_URL no es el endpoint demo, el motor se niega a operar.
- Límites: riesgo por operación, operaciones abiertas, pérdida diaria máxima,
  tamaño máximo de posición y cierre por tiempo.
- Cada orden lleva stop y objetivo desde el momento de abrirla.

Nota sobre el modo demo: requiere que CapitalClient implemente
``open_position``, ``close_position``, ``list_positions`` y
``get_dealing_rules``. Nuestro cliente actual no las expone todavía;
el motor las marca claramente para que sepan qué añadir cuando se quiera
activar el modo real.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import math
import time
from collections import deque
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from ..capital.client import (
    RESOLUTION_SECONDS,
    BaseCapitalClient,
    CapitalError,
    get_capital_client,
)
from ..config import RESOLUTIONS, settings
from . import learner
from . import runtime_config
from ..db import AppMeta, Candle, Flag, Instrument, Prediction, SessionLocal, Trade

logger = logging.getLogger("moneygame.trading")


class TradingError(Exception):
    pass


_trading_lock = asyncio.Lock()
decisions: deque[dict[str, Any]] = deque(maxlen=60)
cycle_state: dict[str, Any] = {
    "last_run_at": None,
    "last_error": None,
    "last_result": None,
    "last_duration_ms": None,
    "running": False,
    "blocked_reason": None,
}

PAUSED_KEY = "trading_paused"
PAPER_ADJUST_KEY = "paper_balance_adjustment"

# --- Supervisión humana (heartbeat obligatorio del frontend) --------------- #
_last_heartbeat_at: float | None = None
_next_run_at: float | None = None
_auto_task: asyncio.Task[None] | None = None
_shared_client: BaseCapitalClient | None = None


def _trading_client() -> BaseCapitalClient:
    """Reutiliza una única sesión con el broker; evita 429 por autenticarse en cada ciclo."""
    global _shared_client
    if _shared_client is None:
        _shared_client = get_capital_client()
    return _shared_client


async def close_shared_client() -> None:
    global _shared_client
    if _shared_client is not None:
        try:
            await _shared_client.close()
        finally:
            _shared_client = None


def record_heartbeat() -> dict[str, Any]:
    """Registra un latido de la UI (informativo; el bot ya no depende de esto)."""
    global _last_heartbeat_at
    _last_heartbeat_at = time.time()
    if cycle_state.get("blocked_reason") == "sin_supervisor":
        cycle_state["blocked_reason"] = None
    return supervisor_status()


def supervisor_status() -> dict[str, Any]:
    now = time.time()
    ttl = runtime_config.supervisor_ttl_seconds()
    if _last_heartbeat_at is None:
        age: float | None = None
        connected = False
    else:
        age = round(now - _last_heartbeat_at, 1)
        connected = age <= ttl
    return {
        "connected": connected,
        "last_heartbeat_at": int(_last_heartbeat_at) if _last_heartbeat_at else None,
        "age_seconds": age,
        "ttl_seconds": ttl,
        "interval_seconds": runtime_config.trading_interval_seconds(),
        "next_run_at": int(_next_run_at) if _next_run_at else None,
        "required": False,
    }


def supervisor_alive() -> bool:
    # Supervisión desactivada: el bot opera sin depender del frontend.
    return True


def start_auto_trader() -> None:
    """Arranca el bucle del bot (corre en segundo plano, sin depender de la UI)."""
    global _auto_task
    if _auto_task is not None and not _auto_task.done():
        return
    _auto_task = asyncio.create_task(_auto_loop(), name="moneygame-auto-trader")
    logger.info(
        "Bucle de trading activo (intervalo %ss, alineado a vela 1m)",
        runtime_config.trading_interval_seconds(),
    )


async def stop_auto_trader() -> None:
    global _auto_task, _next_run_at
    _next_run_at = None
    if _auto_task is None:
        return
    _auto_task.cancel()
    try:
        await _auto_task
    except asyncio.CancelledError:
        pass
    finally:
        _auto_task = None
    await close_shared_client()


def _next_aligned_run(interval: int, now: float | None = None) -> float:
    """Próxima revisión alineada a la vela 1m: :interval, :2*interval, ..., :00 (cierre)."""
    now = time.time() if now is None else now
    interval = max(5, min(60, int(interval)))
    base = math.floor(now / 60) * 60
    for minute in range(3):
        b = base + minute * 60
        marks: list[float] = []
        step = b + interval
        while step < b + 60 - 0.001:
            marks.append(step)
            step += interval
        marks.append(b + 60)  # cierre de vela siempre incluido
        for t in marks:
            if t > now + 0.05:
                return t
    return base + 120


async def _auto_loop() -> None:
    global _next_run_at
    while True:
        interval = runtime_config.trading_interval_seconds()
        next_run = _next_aligned_run(interval)
        _next_run_at = next_run
        await asyncio.sleep(max(0, next_run - time.time()))
        _next_run_at = None
        if not settings.trading_enabled:
            cycle_state["blocked_reason"] = "bot_desactivado"
            continue
        db = SessionLocal()
        try:
            await run_cycle(db)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Ciclo automático de trading falló")
        finally:
            db.close()


# --------------------------------------------------------------------------- #
# Utilidades puras (fáciles de probar)
# --------------------------------------------------------------------------- #
def compute_pnl(direction: str, size: float, entry: float, exit_price: float, cost_pct: float) -> float:
    """P/L con un coste adverso (spread/slippage) en cada lado."""
    sign = 1.0 if direction == "buy" else -1.0
    c = cost_pct / 100.0
    entry_eff = entry * (1.0 + c * sign)
    exit_eff = exit_price * (1.0 - c * sign)
    return size * (exit_eff - entry_eff) * sign


def position_size(
    balance: float,
    entry: float,
    stop: float,
    risk_pct: float,
    max_notional_pct: float,
    min_size: float,
    step: float,
) -> float:
    """Tamaño para arriesgar ``risk_pct`` del balance hasta el stop (0 si no cabe)."""
    distance = abs(entry - stop)
    if balance <= 0 or entry <= 0 or distance <= 0 or step <= 0:
        return 0.0
    size = balance * (risk_pct / 100.0) / distance
    size = min(size, balance * (max_notional_pct / 100.0) / entry)
    size = math.floor(size / step + 1e-9) * step
    size = round(size, 6)
    return size if size >= min_size else 0.0


def resolve_trade(
    direction: str,
    stop: float,
    target: float,
    opened_at: int,
    candles: list[dict[str, Any]],
    now: int,
    max_hold_seconds: float,
) -> dict[str, Any] | None:
    """Decide si una operación se cerró, mirando velas posteriores a la entrada.

    Reglas conservadoras: si en una misma vela se tocan stop y objetivo se asume
    que se tocó primero el stop; un gap a través del stop sale en la apertura
    (peor precio).
    """
    for candle in sorted(candles, key=lambda c: c["ts"]):
        if candle["ts"] < opened_at:
            continue
        o, h, l = float(candle["open"]), float(candle["high"]), float(candle["low"])
        if direction == "buy":
            if l <= stop:
                return {"exit_price": min(stop, o), "reason": "stop", "closed_at": int(candle["ts"])}
            if h >= target:
                return {"exit_price": max(target, o), "reason": "target", "closed_at": int(candle["ts"])}
        else:
            if h >= stop:
                return {"exit_price": max(stop, o), "reason": "stop", "closed_at": int(candle["ts"])}
            if l <= target:
                return {"exit_price": min(target, o), "reason": "target", "closed_at": int(candle["ts"])}

    if now - opened_at >= max_hold_seconds:
        last_close = float(candles[-1]["close"]) if candles else None
        return {"exit_price": last_close, "reason": "timeout", "closed_at": now}
    return None


def _explore(signal_key: str, rate: float) -> bool:
    """Exploración determinista: depende solo de la clave de la señal."""
    bucket = int(hashlib.sha256(signal_key.encode()).hexdigest()[:8], 16) % 1000
    return bucket < int(rate * 1000)


# --------------------------------------------------------------------------- #
# Estado / configuración
# --------------------------------------------------------------------------- #
def is_paused(db: Session) -> bool:
    row = db.get(AppMeta, PAUSED_KEY)
    return bool(row and row.value == "1")


def set_paused(db: Session, paused: bool) -> None:
    row = db.get(AppMeta, PAUSED_KEY)
    if row is None:
        db.add(AppMeta(key=PAUSED_KEY, value="1" if paused else "0"))
    else:
        row.value = "1" if paused else "0"
    db.commit()


def set_enabled(db: Session, enabled: bool) -> bool:
    return runtime_config.set_trading_enabled(db, enabled)


def check_config() -> None:
    mode = settings.trading_mode.lower()
    if mode not in ("paper", "demo"):
        raise TradingError(f"TRADING_MODE inválido: '{mode}' (usa paper o demo)")
    if mode == "demo":
        if settings.data_source.lower() != "capital":
            raise TradingError("TRADING_MODE=demo requiere DATA_SOURCE=capital")
        if "demo" not in settings.capital_base_url.lower():
            raise TradingError(
                "Por seguridad solo se opera en la cuenta DEMO: "
                "CAPITAL_BASE_URL debe ser el endpoint demo"
            )


def _log(epic: str, action: str, reason: str, resolution: str | None = None) -> None:
    decisions.appendleft(
        {
            "at": int(time.time()),
            "epic": epic,
            "action": action,
            "reason": reason,
            "resolution": resolution,
        }
    )
    logger.info(
        "[%s%s] %s: %s",
        epic,
        f" {runtime_config.label(resolution)}" if resolution else "",
        action,
        reason,
    )


_logged_once: set[str] = set()


def _log_once(key: str, epic: str, action: str, reason: str, resolution: str | None = None) -> None:
    """Evita repetir en cada ciclo el motivo por el que se descarta una misma señal."""
    token = f"{key}|{action}|{reason}"
    if token in _logged_once:
        return
    if len(_logged_once) > 5000:
        _logged_once.clear()
    _logged_once.add(token)
    _log(epic, action, reason, resolution)


def _interval(resolution: str | None = None) -> int:
    return RESOLUTION_SECONDS.get(resolution or settings.flags_resolution, 900)


def _max_age_bars(interval: int) -> int:
    # En timeframes cortos (1m/5m) 3 velas expiran demasiado rápido; mínimo ~30 min.
    if interval < 900:
        return max(settings.signal_max_age_bars, math.ceil(1800 / interval))
    return settings.signal_max_age_bars


def _latest_candle(db: Session, instrument_id: int, resolution: str | None = None):
    return (
        db.query(Candle)
        .filter_by(
            instrument_id=instrument_id,
            resolution=resolution or settings.flags_resolution,
        )
        .order_by(Candle.ts.desc())
        .first()
    )


def _candles_since(
    db: Session, instrument_id: int, since_ts: int, resolution: str | None = None
) -> list[dict[str, Any]]:
    rows = (
        db.query(Candle)
        .filter(
            Candle.instrument_id == instrument_id,
            Candle.resolution == (resolution or settings.flags_resolution),
            Candle.ts >= since_ts,
        )
        .order_by(Candle.ts.asc())
        .all()
    )
    return [
        {"ts": r.ts, "open": r.open, "high": r.high, "low": r.low, "close": r.close}
        for r in rows
    ]


def _paper_pnl(db: Session) -> float:
    return sum(
        t.pnl or 0.0 for t in db.query(Trade).filter_by(status="closed", mode="paper").all()
    )


def _paper_adjustment(db: Session) -> float:
    row = db.get(AppMeta, PAPER_ADJUST_KEY)
    try:
        return float(row.value) if row is not None else 0.0
    except (TypeError, ValueError):
        return 0.0


def _paper_balance(db: Session) -> float:
    return settings.paper_start_balance + _paper_pnl(db) + _paper_adjustment(db)


def set_paper_balance(db: Session, amount: float) -> float:
    """Fija el balance paper a ``amount`` ajustando el desplazamiento persistido."""
    if amount < 0:
        raise TradingError("El balance no puede ser negativo")
    adjustment = amount - settings.paper_start_balance - _paper_pnl(db)
    row = db.get(AppMeta, PAPER_ADJUST_KEY)
    if row is None:
        db.add(AppMeta(key=PAPER_ADJUST_KEY, value=str(round(adjustment, 4))))
    else:
        row.value = str(round(adjustment, 4))
    db.commit()
    return _paper_balance(db)


def reset_paper_balance(db: Session) -> float:
    """Devuelve el balance paper a su valor inicial configurado."""
    return set_paper_balance(db, settings.paper_start_balance)


_account_cache: dict[str, Any] = {"at": 0.0, "data": None}


async def get_account(db: Session, ttl: float = 10.0) -> dict[str, Any]:
    """Balance de la cuenta en uso (paper local o demo real de Capital)."""
    mode = settings.trading_mode.lower()
    if mode != "demo":
        balance = _paper_balance(db)
        return {
            "mode": mode,
            "currency": "USD",
            "balance": round(balance, 2),
            "available": round(balance, 2),
            "deposit": settings.paper_start_balance,
            "profit_loss": round(balance - settings.paper_start_balance, 2),
            "source": "paper",
        }
    now = time.time()
    if _account_cache["data"] is not None and now - float(_account_cache["at"]) < ttl:
        return {**_account_cache["data"], "mode": mode, "source": "capital"}
    info = await _trading_client().get_account_info()
    _account_cache["at"] = now
    _account_cache["data"] = info
    return {"mode": mode, "source": "capital", **info}


async def top_up_demo(amount: float) -> dict[str, Any]:
    """Añade fondos ficticios a la cuenta DEMO y refresca la caché de balance."""
    result = await _trading_client().top_up_demo_account(amount)
    _account_cache["at"] = 0.0
    _account_cache["data"] = None
    return result


def _realized_today(db: Session, mode: str) -> float:
    midnight = int(
        datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    )
    rows = (
        db.query(Trade)
        .filter(Trade.status == "closed", Trade.mode == mode, Trade.closed_at >= midnight)
        .all()
    )
    return sum(t.pnl or 0.0 for t in rows)


# --------------------------------------------------------------------------- #
# Cierre de operaciones
# --------------------------------------------------------------------------- #
def _finalize(
    db: Session, trade: Trade, exit_price: float, reason: str, closed_at: int
) -> None:
    cost = settings.paper_cost_pct if trade.mode == "paper" else 0.0
    pnl = compute_pnl(trade.direction, trade.size, trade.entry_price, exit_price, cost)
    trade.status = "closed"
    trade.exit_price = round(exit_price, 6)
    trade.exit_reason = reason
    trade.closed_at = closed_at
    trade.pnl = round(pnl, 4)
    trade.r_multiple = round(pnl / trade.risk_amount, 4) if trade.risk_amount > 0 else 0.0
    db.commit()
    _log(
        trade.epic,
        "cierre",
        f"{trade.direction} cerrada por {reason}: P/L {trade.pnl:+.2f} ({trade.r_multiple:+.2f}R)",
        trade.resolution,
    )


async def manage_open_trades(db: Session, client: BaseCapitalClient | None) -> int:
    mode = settings.trading_mode.lower()
    open_trades = db.query(Trade).filter_by(status="open", mode=mode).all()
    if not open_trades:
        return 0

    open_deal_ids: set[str] | None = None
    if mode == "demo" and client is not None:
        try:
            open_deal_ids = {p["deal_id"] for p in await client.list_positions()}
        except (CapitalError, NotImplementedError) as exc:
            logger.warning(
                "No se pudieron leer las posiciones; se reintenta luego: %s", exc
            )
            return 0

    now = int(time.time())
    closed = 0
    touched: set[str] = set()  # resoluciones cuyo modelo hay que reentrenar

    for trade in open_trades:
        res = trade.resolution or settings.flags_resolution
        max_hold = settings.max_hold_bars * _interval(res)  # el límite de tiempo depende de la vela
        instrument = db.query(Instrument).filter_by(epic=trade.epic).one_or_none()
        candles = _candles_since(db, instrument.id, trade.opened_at, res) if instrument else []
        last = _latest_candle(db, instrument.id, res) if instrument else None
        last_close = float(last.close) if last else trade.entry_price
        timed_out = now - trade.opened_at >= max_hold

        if mode == "demo":
            assert open_deal_ids is not None
            if trade.deal_id in open_deal_ids:
                if not timed_out:
                    continue
                try:
                    await client.close_position(trade.deal_id)  # type: ignore[union-attr]
                except (CapitalError, NotImplementedError) as exc:
                    logger.warning("No se pudo cerrar %s por tiempo: %s", trade.deal_id, exc)
                    continue
                _finalize(db, trade, last_close, "timeout", now)
                closed += 1
                touched.add(res)
                continue
            # El broker ya la cerró (stop/objetivo/manual). Se estima el precio de salida.
            result = resolve_trade(
                trade.direction, trade.stop, trade.target, trade.opened_at, candles, now, float("inf")
            )
            if result and result["exit_price"] is not None:
                _finalize(db, trade, result["exit_price"], result["reason"], result["closed_at"])
            else:
                _finalize(db, trade, last_close, "closed_externally", now)
            closed += 1
            touched.add(res)
            continue

        result = resolve_trade(
            trade.direction, trade.stop, trade.target, trade.opened_at, candles, now, max_hold
        )
        if result is None:
            continue
        exit_price = result["exit_price"] if result["exit_price"] is not None else last_close
        _finalize(db, trade, exit_price, result["reason"], result["closed_at"])
        closed += 1
        touched.add(res)

    for res in touched:
        learner.retrain(db, res)
    return closed


# --------------------------------------------------------------------------- #
# Entradas
# --------------------------------------------------------------------------- #
def _latest_prediction(
    db: Session, instrument_id: int, resolution: str | None = None
) -> dict[str, Any] | None:
    row = (
        db.query(Prediction)
        .filter_by(
            instrument_id=instrument_id,
            resolution=resolution or settings.flags_resolution,
        )
        .order_by(Prediction.created_at.desc(), Prediction.id.desc())
        .first()
    )
    if row is None:
        return None
    try:
        components = json.loads(row.components or "{}")
    except json.JSONDecodeError:
        components = {}
    return {"direction": row.direction, "probability": row.probability, "components": components}


def _collect_candidates(db: Session, now: int) -> list[dict[str, Any]]:
    """Señales válidas y recientes de TODAS las resoluciones activas, sin tocar el broker."""
    mode = settings.trading_mode.lower()
    instruments = db.query(Instrument).filter_by(active=True).all()
    candidates: list[dict[str, Any]] = []

    for resolution in settings.trade_resolution_list:
        interval = _interval(resolution)
        state = learner.load_state(db, resolution)
        learned = int(state.get("n", 0)) >= settings.min_trades_to_learn

        for instrument in instruments:
            last = _latest_candle(db, instrument.id, resolution)
            if last is None:
                _log_once(
                    f"nodata:{instrument.epic}:{resolution}",
                    instrument.epic,
                    "omitida",
                    "sin velas para esta resolución (actualiza datos)",
                    resolution,
                )
                continue
            flag = (
                db.query(Flag)
                .filter_by(
                    instrument_id=instrument.id,
                    resolution=resolution,
                    status="completed",
                )
                .filter(Flag.breakout_ts.isnot(None))
                .order_by(Flag.breakout_ts.desc())
                .first()
            )
            if flag is None or flag.target is None or flag.stop is None:
                _log_once(
                    f"noflag:{instrument.epic}:{resolution}",
                    instrument.epic,
                    "omitida",
                    "sin bandera completada con ruptura en esta resolución",
                    resolution,
                )
                continue

            key = f"{instrument.epic}:{flag.resolution}:{flag.pole_start_ts}:{flag.breakout_ts}"
            if db.query(Trade).filter_by(signal_key=key).first() is not None:
                continue  # ya se operó (o se evaluó) esta señal

            age_bars = (last.ts - flag.breakout_ts) / interval
            if age_bars < 1:
                _log_once(
                    key,
                    instrument.epic,
                    "omitida",
                    "ruptura en la vela actual (esperando cierre)",
                    resolution,
                )
                continue
            max_age = _max_age_bars(interval)
            if age_bars > max_age:
                _log_once(
                    key,
                    instrument.epic,
                    "omitida",
                    f"ruptura demasiado antigua ({age_bars:.1f} velas; máx {max_age})",
                    resolution,
                )
                continue
            if now - last.ts > 4 * interval:
                _log_once(
                    key,
                    instrument.epic,
                    "omitida",
                    "datos desactualizados (mercado cerrado?)",
                    resolution,
                )
                continue
            if flag.quality < settings.min_flag_quality:
                _log_once(
                    key,
                    instrument.epic,
                    "omitida",
                    f"calidad {flag.quality:.2f} < {settings.min_flag_quality:.2f}",
                    resolution,
                )
                continue
            open_query = db.query(Trade).filter_by(epic=instrument.epic, status="open", mode=mode)
            if mode == "paper":
                # En simulación cada resolución lleva su propia operación, para poder compararlas.
                open_query = open_query.filter_by(resolution=resolution)
            if open_query.first() is not None:
                _log_once(key, instrument.epic, "omitida", "ya hay una posición abierta", resolution)
                continue

            direction = "buy" if flag.direction == "bull" else "sell"
            entry = float(last.close)
            risk_dist = abs(entry - flag.stop)
            reward_dist = abs(flag.target - entry)
            valid_side = (
                (direction == "buy" and flag.stop < entry < flag.target)
                or (direction == "sell" and flag.target < entry < flag.stop)
            )
            if not valid_side or risk_dist <= 0:
                _log_once(
                    key,
                    instrument.epic,
                    "omitida",
                    "el precio ya salió del rango stop/objetivo",
                    resolution,
                )
                continue
            rr = reward_dist / risk_dist
            if rr < settings.min_reward_risk:
                _log_once(
                    key,
                    instrument.epic,
                    "omitida",
                    f"ganancia/riesgo {rr:.2f} < {settings.min_reward_risk:.2f}",
                    resolution,
                )
                continue

            prediction = _latest_prediction(db, instrument.id, resolution)
            features = learner.build_features(flag.quality, rr, direction, prediction)
            p_win = learner.predict_win_probability(state["weights"], features)
            expected_r = p_win * rr - (1.0 - p_win)

            if learned and expected_r < settings.min_expected_r:
                if _explore(key, settings.explore_rate):
                    _log_once(
                        key,
                        instrument.epic,
                        "exploración",
                        f"ventaja esperada {expected_r:+.2f}R; se toma para aprender",
                        resolution,
                    )
                else:
                    _log_once(
                        key,
                        instrument.epic,
                        "omitida",
                        f"el modelo ve poca ventaja ({expected_r:+.2f}R, P(ganar) {p_win:.0%})",
                        resolution,
                    )
                    continue

            candidates.append(
                {
                    "instrument": instrument,
                    "flag": flag,
                    "key": key,
                    "resolution": resolution,
                    "direction": direction,
                    "entry": entry,
                    "rr": rr,
                    "features": features,
                    "p_win": p_win,
                    "expected_r": expected_r,
                }
            )

    candidates.sort(key=lambda c: (c["expected_r"], c["flag"].quality), reverse=True)
    return candidates


async def open_new_trades(
    db: Session, client: BaseCapitalClient | None, now: int
) -> int:
    mode = settings.trading_mode.lower()

    open_count = db.query(Trade).filter_by(status="open", mode=mode).count()
    if open_count >= settings.max_open_trades:
        return 0

    if mode == "paper":
        balance = _paper_balance(db)
    else:
        assert client is not None
        balance = float((await client.get_account_info())["balance"])

    realized = _realized_today(db, mode)
    if realized <= -balance * settings.max_daily_loss_pct / 100.0:
        _log("*", "bloqueado", f"pérdida diaria máxima alcanzada ({realized:+.2f})")
        return 0

    opened = 0
    for cand in _collect_candidates(db, now):
        if open_count + opened >= settings.max_open_trades:
            break
        instrument: Instrument = cand["instrument"]
        flag: Flag = cand["flag"]
        direction: str = cand["direction"]
        resolution: str = cand["resolution"]
        entry: float = cand["entry"]
        deal_id: str | None = None
        rules = {"min_size": 0.001, "step": 0.001}

        if mode == "demo":
            assert client is not None
            # En la cuenta demo hay una sola posición por instrumento aunque varias
            # resoluciones den señal a la vez (el broker no distingue entre ellas).
            if (
                db.query(Trade)
                .filter_by(epic=instrument.epic, status="open", mode="demo")
                .first()
            ):
                _log(instrument.epic, "omitida", "ya hay una posición abierta", resolution)
                continue
            try:
                market = await client.get_market(instrument.epic)
                if not market or str(market.get("market_status") or "").upper() != "TRADEABLE":
                    _log(instrument.epic, "omitida", "mercado no operable ahora", resolution)
                    continue
                quote = market.get("offer") if direction == "buy" else market.get("bid")
                if quote:
                    entry = float(quote)
                rules = await client.get_dealing_rules(instrument.epic)  # type: ignore[attr-defined]
            except (CapitalError, NotImplementedError, AttributeError) as exc:
                _log(instrument.epic, "error", f"sin cotización: {exc}", resolution)
                continue
            # Recalcular con el precio real de entrada.
            valid = (
                (direction == "buy" and flag.stop < entry < flag.target)
                or (direction == "sell" and flag.target < entry < flag.stop)
            )
            rr = abs(flag.target - entry) / max(abs(entry - flag.stop), 1e-12)
            if not valid or rr < settings.min_reward_risk:
                _log(
                    instrument.epic,
                    "omitida",
                    "con el precio real ya no cumple ganancia/riesgo",
                    resolution,
                )
                continue

        size = position_size(
            balance,
            entry,
            flag.stop,
            settings.risk_per_trade_pct,
            settings.max_notional_pct,
            rules["min_size"],
            rules["step"],
        )
        if size <= 0:
            _log(
                instrument.epic,
                "omitida",
                "tamaño calculado por debajo del mínimo permitido",
                resolution,
            )
            continue

        if mode == "demo":
            assert client is not None
            try:
                placed = await client.open_position(  # type: ignore[attr-defined]
                    instrument.epic, direction, size, round(flag.stop, 5), round(flag.target, 5)
                )
            except (CapitalError, NotImplementedError, AttributeError) as exc:
                _log(instrument.epic, "error", f"orden rechazada: {exc}", resolution)
                continue
            deal_id = placed["deal_id"]
            if placed.get("level"):
                entry = float(placed["level"])
            size = float(placed.get("size") or size)

        trade = Trade(
            signal_key=cand["key"],
            epic=instrument.epic,
            symbol=instrument.symbol,
            direction=direction,
            mode=mode,
            resolution=resolution,
            status="open",
            size=size,
            entry_price=round(entry, 6),
            stop=float(flag.stop),
            target=float(flag.target),
            risk_amount=round(size * abs(entry - flag.stop), 4),
            opened_at=now,
            p_win=round(cand["p_win"], 4),
            deal_id=deal_id,
            features=json.dumps(cand["features"]),
        )
        db.add(trade)
        db.commit()
        opened += 1
        _log(
            instrument.epic,
            "apertura",
            f"{direction} x{size} @ {entry:.4f} stop {flag.stop:.4f} objetivo {flag.target:.4f} "
            f"(R:R {cand['rr']:.2f}, P(ganar) {cand['p_win']:.0%})",
            resolution,
        )

    return opened


# --------------------------------------------------------------------------- #
# Ciclo principal
# --------------------------------------------------------------------------- #
async def run_cycle(db: Session, supervised: bool = False) -> dict[str, Any]:
    if not settings.trading_enabled:
        return {"enabled": False}


    async with _trading_lock:
        started = time.perf_counter()
        cycle_state["running"] = True
        cycle_state["blocked_reason"] = None
        cycle_state["last_run_at"] = int(time.time())
        try:
            check_config()
            mode = settings.trading_mode.lower()
            client = _trading_client() if mode == "demo" else None
            closed = await manage_open_trades(db, client)
            opened = 0
            if not is_paused(db):
                opened = await open_new_trades(db, client, int(time.time()))
            result = {"enabled": True, "mode": mode, "closed": closed, "opened": opened}
            cycle_state["last_error"] = None
        except (TradingError, CapitalError) as exc:
            cycle_state["last_error"] = str(exc)
            logger.error("Ciclo de trading: %s", exc)
            result = {"enabled": True, "error": str(exc)}
        finally:
            cycle_state["running"] = False
            cycle_state["last_duration_ms"] = int((time.perf_counter() - started) * 1000)
        cycle_state["last_result"] = result
        return result


async def close_trade_now(db: Session, trade_id: int) -> Trade:
    trade = db.get(Trade, trade_id)
    if trade is None or trade.status != "open":
        raise TradingError("Operación no encontrada o ya cerrada")
    instrument = db.query(Instrument).filter_by(epic=trade.epic).one_or_none()
    last = _latest_candle(db, instrument.id, trade.resolution) if instrument else None
    price = float(last.close) if last else trade.entry_price
    async with _trading_lock:
        if trade.mode == "demo":
            check_config()
            client = _trading_client()
            if trade.deal_id:
                await client.close_position(trade.deal_id)  # type: ignore[attr-defined]
        _finalize(db, trade, price, "manual", int(time.time()))
    learner.retrain(db, trade.resolution)
    return trade


# --------------------------------------------------------------------------- #
# Lectura para la API
# --------------------------------------------------------------------------- #
def trade_view(db: Session, trade: Trade) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": trade.id,
        "epic": trade.epic,
        "symbol": trade.symbol,
        "direction": trade.direction,
        "mode": trade.mode,
        "resolution": trade.resolution,
        "status": trade.status,
        "size": trade.size,
        "entry_price": trade.entry_price,
        "stop": trade.stop,
        "target": trade.target,
        "opened_at": trade.opened_at,
        "closed_at": trade.closed_at,
        "exit_price": trade.exit_price,
        "exit_reason": trade.exit_reason,
        "pnl": trade.pnl,
        "r_multiple": trade.r_multiple,
        "p_win": trade.p_win,
        "deal_id": trade.deal_id,
        "last_price": None,
        "unrealized_pnl": None,
        "stop_distance_pct": None,
        "target_distance_pct": None,
    }
    if trade.status == "open":
        instrument = db.query(Instrument).filter_by(epic=trade.epic).one_or_none()
        last = _latest_candle(db, instrument.id, trade.resolution) if instrument else None
        if last is not None:
            cost = settings.paper_cost_pct if trade.mode == "paper" else 0.0
            data["last_price"] = last.close
            data["unrealized_pnl"] = round(
                compute_pnl(trade.direction, trade.size, trade.entry_price, last.close, cost), 2
            )
            if last.close:
                data["stop_distance_pct"] = round(
                    abs(last.close - trade.stop) / last.close * 100, 2
                )
                data["target_distance_pct"] = round(
                    abs(trade.target - last.close) / last.close * 100, 2
                )
    return data


def _trade_stats(trades: list[Trade]) -> dict[str, Any]:
    wins = [t for t in trades if (t.r_multiple or 0) > 0]
    gross_win = sum(t.pnl for t in trades if (t.pnl or 0) > 0)
    gross_loss = -sum(t.pnl for t in trades if (t.pnl or 0) < 0)
    return {
        "closed": len(trades),
        "wins": len(wins),
        "win_rate": round(len(wins) / len(trades), 4) if trades else None,
        "avg_r": round(sum(t.r_multiple or 0.0 for t in trades) / len(trades), 3) if trades else None,
        "total_pnl": round(sum(t.pnl or 0.0 for t in trades), 2),
        "profit_factor": round(gross_win / gross_loss, 2) if gross_loss > 0 else None,
    }


def resolution_stats(db: Session) -> list[dict[str, Any]]:
    """Resultados del bot separados por resolución, para comparar en cuál acierta más."""
    mode = settings.trading_mode.lower()
    active = settings.trade_resolution_list
    trades = db.query(Trade).filter_by(mode=mode).all()
    used = {t.resolution for t in trades}
    keys = [r for r in RESOLUTIONS if r in set(active) | used]

    rows: list[dict[str, Any]] = []
    for res in keys:
        closed = [t for t in trades if t.resolution == res and t.status == "closed"]
        open_count = sum(1 for t in trades if t.resolution == res and t.status == "open")
        state = learner.load_state(db, res)
        info = learner.describe(state, settings.min_trades_to_learn)
        rows.append(
            {
                "resolution": res,
                "label": runtime_config.label(res),
                "seconds": RESOLUTION_SECONDS.get(res, 900),
                "active": res in active,
                "open": open_count,
                **_trade_stats(closed),
                "phase": info["phase"],
                "samples": info["samples"],
                "min_trades_to_learn": info["min_trades_to_learn"],
                # con menos operaciones que las necesarias para aprender, el % de acierto es casi azar
                "reliable": len(closed) >= settings.min_trades_to_learn,
            }
        )
    rows.sort(key=lambda r: r["seconds"])
    return rows


def get_status(db: Session) -> dict[str, Any]:
    mode = settings.trading_mode.lower()
    closed = db.query(Trade).filter_by(status="closed", mode=mode).all()
    open_trades = db.query(Trade).filter_by(status="open", mode=mode).all()
    wins = [t for t in closed if (t.r_multiple or 0) > 0]
    gross_win = sum(t.pnl for t in closed if (t.pnl or 0) > 0)
    gross_loss = -sum(t.pnl for t in closed if (t.pnl or 0) < 0)
    total_pnl = sum(t.pnl or 0.0 for t in closed)
    main_res = settings.trade_resolution_list[0]
    learners = {
        res: learner.describe(learner.load_state(db, res), settings.min_trades_to_learn)
        for res in settings.trade_resolution_list
    }

    config_error: str | None = None
    try:
        check_config()
    except TradingError as exc:
        config_error = str(exc)

    return {
        "enabled": settings.trading_enabled,
        "mode": mode,
        "paused": is_paused(db),
        "config_error": config_error,
        "supervisor": supervisor_status(),
        "interval_seconds": runtime_config.trading_interval_seconds(),
        "thresholds": runtime_config.thresholds(),
        "warning": (
            "Estás usando datos MOCK (sintéticos): los resultados no significan nada."
            if settings.data_source.lower() == "mock"
            else None
        ),
        "paper_balance": round(_paper_balance(db), 2) if mode == "paper" else None,
        "open_trades": len(open_trades),
        "closed_trades": len(closed),
        "wins": len(wins),
        "win_rate": round(len(wins) / len(closed), 4) if closed else None,
        "total_pnl": round(total_pnl, 2),
        "avg_r": round(sum(t.r_multiple or 0.0 for t in closed) / len(closed), 3) if closed else None,
        "profit_factor": round(gross_win / gross_loss, 2) if gross_loss > 0 else None,
        "learner": learners[main_res],
        "learner_resolution": main_res,
        "learners": learners,
        "limits": {
            "risk_per_trade_pct": settings.risk_per_trade_pct,
            "max_open_trades": settings.max_open_trades,
            "max_daily_loss_pct": settings.max_daily_loss_pct,
            "min_flag_quality": settings.min_flag_quality,
            "min_reward_risk": settings.min_reward_risk,
        },
        "cycle": cycle_state,
    }
