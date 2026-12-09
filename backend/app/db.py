from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    event,
)
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    Session,
    mapped_column,
    relationship,
    sessionmaker,
)

from .config import settings


class Base(DeclarativeBase):
    pass


class Instrument(Base):
    __tablename__ = "instruments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    epic: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255))
    symbol: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(32), default="ETF")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    currency: Mapped[str] = mapped_column(String(8), default="USD")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc)
    )

    candles: Mapped[list["Candle"]] = relationship(back_populates="instrument", cascade="all, delete-orphan")
    flags: Mapped[list["Flag"]] = relationship(back_populates="instrument", cascade="all, delete-orphan")
    news: Mapped[list["NewsItem"]] = relationship(back_populates="instrument", cascade="all, delete-orphan")
    predictions: Mapped[list["Prediction"]] = relationship(back_populates="instrument", cascade="all, delete-orphan")
    trades: Mapped[list["Trade"]] = relationship(back_populates="instrument", cascade="all, delete-orphan")
    prediction_outcomes: Mapped[list["PredictionOutcome"]] = relationship(back_populates="instrument", cascade="all, delete-orphan")
    candle_predictions: Mapped[list["CandlePrediction"]] = relationship(back_populates="instrument", cascade="all, delete-orphan")


class Candle(Base):
    __tablename__ = "candles"
    __table_args__ = (UniqueConstraint("instrument_id", "resolution", "ts", name="uq_candle"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id", ondelete="CASCADE"), index=True)
    resolution: Mapped[str] = mapped_column(String(24), index=True)
    ts: Mapped[int] = mapped_column(BigInteger, index=True)
    open: Mapped[float] = mapped_column(Float)
    high: Mapped[float] = mapped_column(Float)
    low: Mapped[float] = mapped_column(Float)
    close: Mapped[float] = mapped_column(Float)
    volume: Mapped[float] = mapped_column(Float, default=0.0)

    instrument: Mapped[Instrument] = relationship(back_populates="candles")


class Flag(Base):
    __tablename__ = "flags"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id", ondelete="CASCADE"), index=True)
    resolution: Mapped[str] = mapped_column(String(24), index=True)
    direction: Mapped[str] = mapped_column(String(8))  # bull | bear
    status: Mapped[str] = mapped_column(String(16))  # forming | completed
    pole_start_ts: Mapped[int] = mapped_column(BigInteger)
    pole_end_ts: Mapped[int] = mapped_column(BigInteger)
    flag_start_ts: Mapped[int] = mapped_column(BigInteger)
    flag_end_ts: Mapped[int] = mapped_column(BigInteger)
    breakout_ts: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    pole_height: Mapped[float] = mapped_column(Float)
    flag_range: Mapped[float] = mapped_column(Float)
    retracement: Mapped[float] = mapped_column(Float)
    quality: Mapped[float] = mapped_column(Float)
    target: Mapped[float | None] = mapped_column(Float, nullable=True)
    stop: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc)
    )

    instrument: Mapped[Instrument] = relationship(back_populates="flags")


class NewsItem(Base):
    __tablename__ = "news_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(Text)
    url: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(128), default="")
    published_at: Mapped[int] = mapped_column(BigInteger, index=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    sentiment: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc)
    )

    instrument: Mapped[Instrument] = relationship(back_populates="news")


class AppMeta(Base):
    __tablename__ = "app_meta"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")


class Prediction(Base):
    __tablename__ = "predictions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id", ondelete="CASCADE"), index=True)
    resolution: Mapped[str] = mapped_column(String(24), default="MINUTE_15")
    direction: Mapped[str] = mapped_column(String(8))  # bull | bear | neutral
    probability: Mapped[float] = mapped_column(Float)
    rationale: Mapped[str] = mapped_column(Text, default="")
    components: Mapped[str] = mapped_column(Text, default="{}")  # JSON string
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc)
    )

    instrument: Mapped[Instrument] = relationship(back_populates="predictions")
    prediction_outcomes: Mapped[list["PredictionOutcome"]] = relationship(back_populates="prediction", cascade="all, delete-orphan")


class PredictionOutcome(Base):
    """Resultado real de una predicción para aprendizaje determinista."""

    __tablename__ = "prediction_outcomes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    prediction_id: Mapped[int] = mapped_column(ForeignKey("predictions.id", ondelete="CASCADE"), index=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id", ondelete="CASCADE"), index=True)
    resolution: Mapped[str] = mapped_column(String(24), index=True)
    predicted_direction: Mapped[str] = mapped_column(String(8))
    predicted_probability: Mapped[float] = mapped_column(Float)
    actual_direction: Mapped[str | None] = mapped_column(String(8), nullable=True)  # bull | bear | none
    correct: Mapped[bool | None] = mapped_column(Boolean, nullable=True)  # True si acertó dirección
    price_at_prediction: Mapped[float] = mapped_column(Float)
    price_at_evaluation: Mapped[float | None] = mapped_column(Float, nullable=True)
    pct_change: Mapped[float | None] = mapped_column(Float, nullable=True)  # cambio % real
    evaluated_at: Mapped[int] = mapped_column(BigInteger, nullable=True)  # ts unix
    components_snapshot: Mapped[str] = mapped_column(Text, default="{}")  # JSON de componentes usados

    prediction: Mapped[Prediction] = relationship(back_populates="prediction_outcomes")
    instrument: Mapped[Instrument] = relationship(back_populates="prediction_outcomes")


class CandlePrediction(Base):
    """Predicción de próxima vela + resultado real (para medir acierto)."""

    __tablename__ = "candle_predictions"
    __table_args__ = (
        UniqueConstraint("instrument_id", "resolution", "candle_ts", name="uq_candle_prediction"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id", ondelete="CASCADE"), index=True)
    resolution: Mapped[str] = mapped_column(String(24), index=True)
    candle_ts: Mapped[int] = mapped_column(BigInteger, index=True)  # vela pronosticada
    direction: Mapped[str] = mapped_column(String(8))  # bull | bear
    probability: Mapped[float] = mapped_column(Float)
    components: Mapped[str] = mapped_column(Text, default="{}")
    actual_direction: Mapped[str | None] = mapped_column(String(8), nullable=True)
    correct: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    evaluated_at: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))

    instrument: Mapped[Instrument] = relationship(back_populates="candle_predictions")


class Trade(Base):
    """Una operación del bot (simulada o en la cuenta demo)."""

    __tablename__ = "trades"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    signal_key: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id", ondelete="CASCADE"), index=True)
    epic: Mapped[str] = mapped_column(String(64), index=True)
    symbol: Mapped[str] = mapped_column(String(64), default="")
    direction: Mapped[str] = mapped_column(String(8))  # buy | sell
    mode: Mapped[str] = mapped_column(String(8), default="paper")  # paper | demo
    resolution: Mapped[str] = mapped_column(String(24), default="MINUTE_15", index=True)
    status: Mapped[str] = mapped_column(String(8), index=True, default="open")  # open | closed
    size: Mapped[float] = mapped_column(Float)
    entry_price: Mapped[float] = mapped_column(Float)
    stop: Mapped[float] = mapped_column(Float)
    target: Mapped[float] = mapped_column(Float)
    risk_amount: Mapped[float] = mapped_column(Float, default=0.0)
    opened_at: Mapped[int] = mapped_column(BigInteger, index=True)
    closed_at: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    exit_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    exit_reason: Mapped[str | None] = mapped_column(String(24), nullable=True)
    pnl: Mapped[float | None] = mapped_column(Float, nullable=True)
    r_multiple: Mapped[float | None] = mapped_column(Float, nullable=True)
    p_win: Mapped[float | None] = mapped_column(Float, nullable=True)
    deal_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    features: Mapped[str] = mapped_column(Text, default="{}")  # JSON usado por el aprendizaje
    note: Mapped[str] = mapped_column(Text, default="")

    instrument: Mapped[Instrument] = relationship(back_populates="trades")


engine = create_engine(
    settings.database_url,
    connect_args={"check_same_thread": False} if settings.database_url.startswith("sqlite") else {},
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

if settings.database_url.startswith("sqlite"):

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.close()


def init_db() -> None:
    Base.metadata.create_all(bind=engine)
    _migrate_trades()


def _migrate_trades() -> None:
    """Añade columnas faltantes a bases de datos creadas con versiones anteriores."""
    from sqlalchemy import inspect, text

    insp = inspect(engine)
    if "trades" not in insp.get_table_names():
        return
    columns = {c["name"] for c in insp.get_columns("trades")}
    if "instrument_id" not in columns:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "ALTER TABLE trades ADD COLUMN instrument_id INTEGER "
                    "REFERENCES instruments(id) ON DELETE CASCADE"
                )
            )


def _wipe_market_data(db: Session) -> None:
    for model in (Prediction, PredictionOutcome, Flag, NewsItem, Candle, Instrument, Trade):
        db.query(model).delete()


def reset_for_data_source(db: Session, data_source: str) -> bool:
    """Wipe stored market data when the configured data source changes.

    Prevents showing stale mock data after switching to the real API (or back).
    Legacy databases (created before the app_meta table existed) are also wiped
    because their data cannot be attributed to a known source.
    Returns True when a reset happened.
    """
    meta = db.get(AppMeta, "data_source")
    if meta is None:
        had_data = db.query(Instrument).count() > 0
        if had_data:
            _wipe_market_data(db)
        db.add(AppMeta(key="data_source", value=data_source))
        db.commit()
        return had_data
    if meta.value == data_source:
        return False
    _wipe_market_data(db)
    meta.value = data_source
    db.commit()
    return True
