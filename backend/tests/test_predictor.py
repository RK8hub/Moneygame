from app.analysis.predictor import predict_next_flag
from app.news.provider import score_sentiment


def flag(direction, quality=0.7, status="completed", resolution="MINUTE_15"):
    return {
        "direction": direction,
        "status": status,
        "quality": quality,
        "resolution": resolution,
    }


def test_forming_flag_sets_direction():
    result = predict_next_flag([flag("bull", 0.8, "forming")], [], news_sentiment=0.4)
    assert result["direction"] == "bull"
    assert 0.5 <= result["probability"] <= 0.95
    assert result["components"]["basis"] == "forming_flag"


def test_negative_sentiment_lowers_bull_confidence():
    positive = predict_next_flag([flag("bull", 0.8, "forming")], [], news_sentiment=0.8)
    negative = predict_next_flag([flag("bull", 0.8, "forming")], [], news_sentiment=-0.8)
    assert positive["probability"] > negative["probability"]


def test_bear_sequence_predicts_bear():
    flags = [flag("bear", 0.6), flag("bear", 0.65), flag("bear", 0.7)]
    result = predict_next_flag(flags, [], news_sentiment=-0.3)
    assert result["direction"] == "bear"


def test_probability_bounds_and_determinism():
    flags = [flag("bull", 0.6), flag("bear", 0.5), flag("bull", 0.7)]
    first = predict_next_flag(flags, [flag("bull", 0.6)], news_sentiment=0.2)
    second = predict_next_flag(flags, [flag("bull", 0.6)], news_sentiment=0.2)
    assert first == second
    assert 0.5 <= first["probability"] <= 0.95
    assert first["direction"] in {"bull", "bear"}


def test_sentiment_lexicon():
    assert score_sentiment("Stocks surge and rally on strong growth") > 0
    assert score_sentiment("Shares plunge on weak results and selloff") < 0
    assert score_sentiment("The fund trades sideways") == 0.0
