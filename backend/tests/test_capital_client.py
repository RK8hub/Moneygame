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
