import time

from app.analysis import candle_feedback, feedback
from app.db import CandlePrediction, Flag, Instrument, PredictionOutcome

from test_trading import make_session


def test_open_candle_is_not_scored():
    db = make_session()
    candle_feedback.record_candle_prediction(
        db, instrument_id=1, resolution="MINUTE_15",
        candle_ts=int(time.time()), direction="bull", probability=0.6,
    )
    assert candle_feedback.evaluate_candle_predictions(db, instrument_id=1, resolution="MINUTE_15") == 0
    assert db.query(CandlePrediction).one().correct is None
    db.close()


def test_prediction_scored_against_next_flag():
    db = make_session()
    db.add(Instrument(id=1, epic="AAPL", name="Apple", symbol="AAPL"))
    feedback.record_prediction(db, 1, "MINUTE_15", "bull", 0.6, "", {}, 100.0)
    db.commit()
    assert feedback.evaluate_pending_predictions(db, {"AAPL": 101.0}) == 0

    ts = int(time.time()) + 900
    db.add(Flag(instrument_id=1, resolution="MINUTE_15", direction="bear", status="completed",
                pole_start_ts=ts, pole_end_ts=ts, flag_start_ts=ts, flag_end_ts=ts,
                breakout_ts=ts, pole_height=1, flag_range=0.5, retracement=0.2, quality=0.7))
    db.commit()
    assert feedback.evaluate_pending_predictions(db, {"AAPL": 101.0}) == 1
    assert db.query(PredictionOutcome).one().correct is False
    db.close()
