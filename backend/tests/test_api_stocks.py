from datetime import date, timedelta

import pytest

import yahoo


def fake_closes(n=100, start=100.0, step=1.0):
    first = date(2026, 1, 1)
    return [
        ((first + timedelta(days=i)).isoformat(), start + step * i)
        for i in range(n)
    ]


@pytest.fixture
def mock_yahoo_ok(monkeypatch):
    def fake_fetch(ticker):
        return {"name": f"{ticker} Inc", "currency": "USD", "closes": fake_closes()}

    monkeypatch.setattr(yahoo, "fetch_stock", fake_fetch)
    monkeypatch.setattr(yahoo, "fetch_usdhkd", lambda: 7.8)


def test_add_stock(client, mock_yahoo_ok):
    resp = client.post("/stocks", json={"ticker": "aapl "})
    assert resp.status_code == 201
    body = resp.json()
    assert body["ticker"] == "AAPL"
    assert body["name"] == "AAPL Inc"
    assert body["prices_saved"] == 100
    assert body["forecast_days"] == 30


def test_add_duplicate_stock_conflicts(client, mock_yahoo_ok):
    client.post("/stocks", json={"ticker": "AAPL"})
    resp = client.post("/stocks", json={"ticker": "AAPL"})
    assert resp.status_code == 409


def test_add_unknown_ticker_404(client, monkeypatch):
    def raise_not_found(ticker):
        raise yahoo.TickerNotFound(f"No Yahoo Finance data for ticker '{ticker}'")

    monkeypatch.setattr(yahoo, "fetch_stock", raise_not_found)
    resp = client.post("/stocks", json={"ticker": "NOTREAL"})
    assert resp.status_code == 404
    assert "NOTREAL" in resp.json()["detail"]


def test_add_stock_yahoo_down_502(client, monkeypatch):
    def raise_error(ticker):
        raise yahoo.YahooError("network down")

    monkeypatch.setattr(yahoo, "fetch_stock", raise_error)
    resp = client.post("/stocks", json={"ticker": "AAPL"})
    assert resp.status_code == 502


def test_list_stocks(client, mock_yahoo_ok):
    client.post("/stocks", json={"ticker": "AAPL"})
    resp = client.get("/stocks")
    assert resp.status_code == 200
    stocks = resp.json()["stocks"]
    assert len(stocks) == 1
    assert stocks[0]["ticker"] == "AAPL"
    assert stocks[0]["latest_close"] == 199.0  # 100 + 99*1


def test_series_has_history_and_forecast(client, mock_yahoo_ok):
    client.post("/stocks", json={"ticker": "AAPL"})
    resp = client.get("/stocks/AAPL/series")
    assert resp.status_code == 200
    body = resp.json()
    assert body["ticker"] == "AAPL"
    assert body["currency"] == "USD"
    assert len(body["history"]) == 100
    assert len(body["forecast"]) == 30
    # linear data forecast continues the trend: last close 199 -> next 200
    assert abs(body["forecast"][0]["predicted_close"] - 200.0) < 1e-6


def test_series_unknown_ticker_404(client):
    assert client.get("/stocks/NOPE/series").status_code == 404


def test_delete_stock(client, mock_yahoo_ok):
    client.post("/stocks", json={"ticker": "AAPL"})
    assert client.delete("/stocks/AAPL").status_code == 200
    assert client.delete("/stocks/AAPL").status_code == 404
    assert client.get("/stocks").json()["stocks"] == []
