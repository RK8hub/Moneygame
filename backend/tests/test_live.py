import json

import pytest

from app.capital.stream import CapitalStreamFeed
from app.live import _change_pct, _live_flag_id, _merge_candle, _merge_quote


class DummyClient:
    session_tokens = {"cst": "cst-token", "securityToken": "security-token"}
    last_auth_at = 0.0


def candle(ts, o, h, l, c, v=0.0):
    return {"ts": ts, "open": o, "high": h, "low": l, "close": c, "volume": v}


def test_merge_same_timestamp_updates_last_candle_and_keeps_volume():
    candles = [candle(1_700_000_000, 100, 101, 99, 100.5, 500)]
    changed = _merge_candle(
        candles,
        candle(1_700_000_000, 100, 102, 98, 101.5),
        260,
    )
    assert changed is True
    assert len(candles) == 1
    assert candles[0]["close"] == 101.5
    assert candles[0]["volume"] == 500


def test_merge_new_timestamp_appends_and_trims():
    candles = [candle(1, 1, 1, 1, 1), candle(2, 1, 1, 1, 1)]
    changed = _merge_candle(candles, candle(3, 2, 2, 2, 2), 2)
    assert changed is True
    assert [c["ts"] for c in candles] == [2, 3]


def test_merge_older_timestamp_replaces_matching_candle():
    candles = [candle(1, 1, 1, 1, 1, 10), candle(2, 2, 2, 2, 2, 20)]
    changed = _merge_candle(candles, candle(1, 1, 3, 1, 3, 0), 10)
    assert changed is True
    assert candles[0]["close"] == 3
    assert candles[0]["volume"] == 10
    assert len(candles) == 2


def test_merge_quote_moves_current_candle_and_starts_new_bucket():
    now = 1_700_000_000
    bucket = (now // 900) * 900
    candles = [candle(bucket, 100, 101, 99, 100.5)]
    assert _merge_quote(candles, 102, "MINUTE_15", 260, now=now) is True
    assert candles[0]["close"] == 102
    assert candles[0]["high"] == 102
    assert _merge_quote(candles, 98, "MINUTE_15", 260, now=now) is True
    assert candles[0]["low"] == 98

    assert _merge_quote(candles, 103, "MINUTE_15", 260, now=bucket + 900) is True
    assert len(candles) == 2
    assert candles[1]["ts"] == bucket + 900
    assert candles[1]["open"] == 98
    assert candles[1]["close"] == 103


def test_change_pct_uses_24h_reference():
    candles = [candle(0, 10, 10, 10, 10), candle(86400, 11, 11, 11, 11)]
    assert _change_pct(candles) == 10.0
    assert _change_pct([]) is None


def test_live_flag_id_is_stable_and_negative():
    flag = {
        "resolution": "MINUTE_15",
        "direction": "bull",
        "pole_start_ts": 1,
        "pole_end_ts": 2,
        "flag_end_ts": 3,
    }
    first = _live_flag_id(flag)
    second = _live_flag_id(dict(flag))
    assert first == second
    assert first < 0


@pytest.mark.asyncio
async def test_stream_parses_ohlc_event_and_ignores_other_price_type():
    ohlc = []
    quotes = []
    statuses = []

    async def on_ohlc(payload):
        ohlc.append(payload)

    async def on_quote(payload):
        quotes.append(payload)

    async def on_status(source, connected, message):
        statuses.append((source, connected, message))

    feed = CapitalStreamFeed(DummyClient(), on_ohlc, on_quote, on_status)

    await feed._handle_raw(
        json.dumps(
            {
                "status": "OK",
                "destination": "ohlc.event",
                "payload": {
                    "resolution": "MINUTE_15",
                    "epic": "AAPL",
                    "type": "classic",
                    "priceType": "bid",
                    "t": 1671714000000,
                    "h": 134.95,
                    "l": 134.85,
                    "o": 134.86,
                    "c": 134.88,
                },
            }
        )
    )
    await feed._handle_raw(
        json.dumps(
            {
                "status": "OK",
                "destination": "ohlc.event",
                "payload": {
                    "resolution": "MINUTE_15",
                    "epic": "AAPL",
                    "priceType": "ask",
                    "t": 1671714000000,
                    "h": 1,
                    "l": 1,
                    "o": 1,
                    "c": 1,
                },
            }
        )
    )
    await feed._handle_raw(
        json.dumps(
            {
                "status": "OK",
                "destination": "quote",
                "payload": {"epic": "AAPL", "bid": 134.8, "ofr": 134.9, "timestamp": 1671714000000},
            }
        )
    )

    assert len(ohlc) == 1
    assert ohlc[0]["epic"] == "AAPL"
    assert ohlc[0]["t"] == 1671714000000
    assert len(quotes) == 1
    assert quotes[0]["bid"] == 134.8
    assert statuses == []


@pytest.mark.asyncio
async def test_stream_subscribe_frame_contains_tokens():
    feed = CapitalStreamFeed(DummyClient(), lambda _: None, lambda _: None, lambda *_: None)
    feed._connected = True
    await feed._send("marketData.subscribe", {"epics": ["AAPL"]})
    frame = json.loads(feed._outbox.get_nowait())
    assert frame["destination"] == "marketData.subscribe"
    assert frame["cst"] == "cst-token"
    assert frame["securityToken"] == "security-token"
    assert frame["payload"] == {"epics": ["AAPL"]}
