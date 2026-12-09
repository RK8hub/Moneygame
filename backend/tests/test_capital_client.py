import pytest

from app.capital.client import CapitalClient, MockCapitalClient


@pytest.mark.asyncio
async def test_mock_search_filters_and_limits():
    client = MockCapitalClient()
    results = await client.search_markets("app", limit=5)
    assert results
    assert any(r["symbol"] == "AAPL" for r in results)
    assert all("bid" in r and "offer" in r and "change_pct" in r for r in results)
    assert len(results) <= 5


@pytest.mark.asyncio
async def test_mock_get_market_catalog_and_fallback():
    client = MockCapitalClient()
    aapl = await client.get_market("AAPL")
    assert aapl is not None
    assert aapl["name"] == "Apple Inc"
    assert aapl["symbol"] == "AAPL"
    assert aapl["kind"] == "SHARE"

    unknown = await client.get_market("SOMETHINGNEW")
    assert unknown is not None
    assert unknown["epic"] == "SOMETHINGNEW"
    assert unknown["name"] == "SOMETHINGNEW"
    assert unknown["symbol"] == "SOMETHINGNEW"
    assert unknown["kind"] == "INSTRUMENT"
    assert unknown["currency"] == "USD"


@pytest.mark.asyncio
async def test_mock_account_info():
    client = MockCapitalClient()
    info = await client.get_account_info()
    assert info == {
        "account_id": "MOCK",
        "account_name": "Demo",
        "account_type": "CFD",
        "currency": "USD",
        "balance": 10000.0,
        "available": 10000.0,
        "deposit": 10000.0,
        "profit_loss": 0.0,
        "status": "OPEN",
    }


@pytest.mark.asyncio
async def test_capital_client_parses_flat_markets(monkeypatch):
    client = CapitalClient()

    async def fake_request(method, path, **kwargs):
        assert method == "GET"
        assert path == "/api/v1/markets"
        assert kwargs["params"] == {"searchTerm": "apple"}
        return {
            "markets": [
                {
                    "epic": "UA.D.AAPL.CASH.IP",
                    "instrumentName": "Apple Inc",
                    "symbol": "AAPL",
                    "instrumentType": "SHARES",
                    "marketStatus": "TRADEABLE",
                    "currency": "USD",
                    "bid": 210.1,
                    "offer": 210.2,
                    "percentageChange": 1.23,
                    "high": 212.0,
                    "low": 208.0,
                },
                {
                    "epic": "UA.D.AAPL2.CASH.IP",
                    "instrumentName": "Apple Inc 2",
                    "symbol": "AAPL2",
                    "instrumentType": "SHARES",
                    "marketStatus": "CLOSED",
                    "bid": 10,
                    "offer": 11,
                },
            ]
        }

    monkeypatch.setattr(client, "_request", fake_request)
    results = await client.search_markets("apple", limit=1)
    assert len(results) == 1
    r = results[0]
    assert r["epic"] == "UA.D.AAPL.CASH.IP"
    assert r["name"] == "Apple Inc"
    assert r["symbol"] == "AAPL"
    assert r["kind"] == "SHARES"
    assert r["market_status"] == "TRADEABLE"
    assert r["currency"] == "USD"
    assert r["bid"] == 210.1
    assert r["offer"] == 210.2
    assert r["change_pct"] == 1.23
    assert r["high"] == 212.0
    assert r["low"] == 208.0


@pytest.mark.asyncio
async def test_capital_client_parses_market_details(monkeypatch):
    client = CapitalClient()

    async def fake_request(method, path, **kwargs):
        assert kwargs["params"] == {"epics": "UA.D.AAPL.CASH.IP"}
        return {
            "marketDetails": [
                {
                    "instrument": {
                        "epic": "UA.D.AAPL.CASH.IP",
                        "symbol": "AAPL",
                        "name": "Apple Inc",
                        "type": "SHARES",
                        "currency": "USD",
                    },
                    "snapshot": {
                        "marketStatus": "TRADEABLE",
                        "bid": 100.0,
                        "offer": 100.5,
                        "percentageChange": -0.5,
                        "high": 101.0,
                        "low": 99.0,
                    },
                }
            ]
        }

    monkeypatch.setattr(client, "_request", fake_request)
    market = await client.get_market("UA.D.AAPL.CASH.IP")
    assert market is not None
    assert market["epic"] == "UA.D.AAPL.CASH.IP"
    assert market["symbol"] == "AAPL"
    assert market["name"] == "Apple Inc"
    assert market["kind"] == "SHARES"
    assert market["currency"] == "USD"
    assert market["market_status"] == "TRADEABLE"
    assert market["bid"] == 100.0
    assert market["offer"] == 100.5
    assert market["change_pct"] == -0.5
    assert market["high"] == 101.0
    assert market["low"] == 99.0


@pytest.mark.asyncio
async def test_capital_client_account_normalization(monkeypatch):
    client = CapitalClient()

    async def fake_request(method, path, **kwargs):
        assert path == "/api/v1/accounts"
        return {
            "accounts": [
                {
                    "accountId": "ACC1",
                    "accountName": "Other",
                    "accountType": "CFD",
                    "preferred": False,
                    "currency": "EUR",
                    "status": "ENABLED",
                    "balance": {"balance": 1.0, "available": 2.0, "deposit": 3.0, "profitLoss": -1.0},
                },
                {
                    "accountId": "ACC2",
                    "accountName": "Main",
                    "accountType": "CFD",
                    "preferred": True,
                    "currency": "USD",
                    "status": "ENABLED",
                    "balance": {"balance": 100.0, "available": 80.0, "deposit": 100.0, "profitLoss": 5.0},
                },
            ]
        }

    monkeypatch.setattr(client, "_request", fake_request)
    info = await client.get_account_info()
    assert info["account_id"] == "ACC2"
    assert info["account_name"] == "Main"
    assert info["account_type"] == "CFD"
    assert info["currency"] == "USD"
    assert info["balance"] == 100.0
    assert info["available"] == 80.0
    assert info["deposit"] == 100.0
    assert info["profit_loss"] == 5.0
    assert info["status"] == "ENABLED"


@pytest.mark.asyncio
async def test_capital_client_open_position_confirms(monkeypatch):
    client = CapitalClient()
    captured = {}

    async def fake_request(method, path, **kwargs):
        if method == "POST" and path == "/api/v1/positions":
            captured["body"] = kwargs.get("json")
            return {"dealReference": "REF1"}
        if method == "GET" and path == "/api/v1/positions":
            return {
                "positions": [
                    {
                        "position": {"dealId": "DEAL1", "direction": "BUY", "size": 2.0},
                        "market": {"epic": "UA.D.AAPL"},
                    }
                ]
            }
        raise AssertionError(f"llamada inesperada {method} {path}")

    async def fake_confirm(reference, attempts=5):
        assert reference == "REF1"
        return {"dealStatus": "ACCEPTED", "dealId": "DEAL1", "level": 101.5, "size": 2.0}

    monkeypatch.setattr(client, "_request", fake_request)
    monkeypatch.setattr(client, "confirm_deal", fake_confirm)
    result = await client.open_position("UA.D.AAPL", "buy", 2.0, stop=95.0, target=120.0)
    assert result["deal_id"] == "DEAL1"
    assert result["level"] == 101.5
    body = captured["body"]
    assert body["direction"] == "BUY"
    assert body["size"] == 2.0
    assert body["stopLevel"] == 95.0
    assert body["profitLevel"] == 120.0


@pytest.mark.asyncio
async def test_capital_client_list_positions_normalizes(monkeypatch):
    client = CapitalClient()

    async def fake_request(method, path, **kwargs):
        assert path == "/api/v1/positions"
        return {
            "positions": [
                {
                    "position": {
                        "dealId": "D1",
                        "direction": "SELL",
                        "size": 3,
                        "level": 50.0,
                        "stopLevel": 55.0,
                        "profitLevel": 40.0,
                        "upl": -2.5,
                    },
                    "market": {"epic": "GOLD", "instrumentName": "Gold"},
                }
            ]
        }

    monkeypatch.setattr(client, "_request", fake_request)
    positions = await client.list_positions()
    assert positions[0]["deal_id"] == "D1"
    assert positions[0]["direction"] == "sell"
    assert positions[0]["size"] == 3.0
    assert positions[0]["stop"] == 55.0
    assert positions[0]["target"] == 40.0


@pytest.mark.asyncio
async def test_top_up_demo_only_demo_and_validates(monkeypatch):
    client = CapitalClient()
    client.base_url = "https://api-capital.backend-capital.com"
    with pytest.raises(Exception):
        await client.top_up_demo_account(100)

    client.base_url = "https://demo-api-capital.backend-capital.com"
    with pytest.raises(Exception):
        await client.top_up_demo_account(0)
    with pytest.raises(Exception):
        await client.top_up_demo_account(200000)

    async def fake_request(method, path, **kwargs):
        assert method == "POST"
        assert path == "/api/v1/accounts/topUp"
        assert kwargs["json"] == {"amount": 500.0}
        return {"ok": True}

    monkeypatch.setattr(client, "_request", fake_request)
    result = await client.top_up_demo_account(500)
    assert result["amount"] == 500.0
