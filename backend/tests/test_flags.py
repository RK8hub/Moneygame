from app.analysis.flags import detect_flags


def candle(ts, o, h, l, c, v):
    return {"ts": ts, "open": o, "high": h, "low": l, "close": c, "volume": v}


def build_bull_flag_series():
    candles = []
    ts = 1_700_000_000

    for _ in range(40):
        candles.append(candle(ts, 100, 100.4, 99.6, 100, 800_000))
        ts += 900

    price = 100.0
    for _ in range(8):
        o = price
        c = o + 2
        candles.append(candle(ts, o, c + 0.3, o - 0.3, c, 2_000_000))
        ts += 900
        price = c

    flag_prices = [(116, 115.4), (115.4, 115.8), (115.8, 115.2), (115.2, 115.6),
                   (115.6, 115.3), (115.3, 115.7), (115.7, 115.4), (115.4, 115.6)]
    for o, c in flag_prices:
        candles.append(candle(ts, o, max(o, c) + 0.5, min(o, c) - 0.5, c, 400_000))
        ts += 900

    candles.append(candle(ts, 115.6, 120.2, 115.5, 120.0, 3_000_000))
    ts += 900
    for _ in range(10):
        candles.append(candle(ts, 120, 120.4, 119.6, 120, 700_000))
        ts += 900

    return candles


def test_detects_known_bull_flag():
    flags = detect_flags(build_bull_flag_series(), "MINUTE_15")
    assert flags, "expected at least one flag"
    bull_completed = [f for f in flags if f["direction"] == "bull" and f["status"] == "completed"]
    assert bull_completed, "expected a completed bull flag"
    flag = bull_completed[0]
    assert flag["pole_height"] > 0
    assert flag["target"] is not None and flag["target"] > flag["stop"]
    assert 0.0 <= flag["quality"] <= 1.0


def test_flags_are_ordered_and_well_formed():
    from app.capital.client import _generate_mock_candles

    for epic in ("SPY", "QQQ", "GLD"):
        candles = _generate_mock_candles(epic, "MINUTE_15", 260)
        flags = detect_flags(candles, "MINUTE_15")
        assert flags, f"expected flags for {epic}"
        timestamps = [f["pole_start_ts"] for f in flags]
        assert timestamps == sorted(timestamps)
        for flag in flags:
            assert flag["direction"] in {"bull", "bear"}
            assert flag["status"] in {"forming", "completed"}
            assert 0.0 <= flag["quality"] <= 1.0
            assert flag["pole_height"] > 0
            assert flag["flag_range"] >= 0
            if flag["status"] == "completed":
                assert flag["breakout_ts"] is not None
                assert flag["target"] is not None
                assert flag["stop"] is not None


def test_too_few_candles_returns_empty():
    candles = [candle(i, 100, 100.2, 99.8, 100, 1_000) for i in range(5)]
    assert detect_flags(candles, "MINUTE_15") == []


def test_unknown_live_volume_does_not_block_breakout():
    series = build_bull_flag_series()
    for item in series:
        item["volume"] = 0

    flags = detect_flags(series, "MINUTE_15")
    assert any(f["direction"] == "bull" and f["status"] == "completed" for f in flags)
