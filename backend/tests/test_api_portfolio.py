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


@pytest.fixture
def with_stock(client, mock_yahoo_ok):
    client.post("/stocks", json={"ticker": "AAPL"})
    return client


def test_add_position(with_stock):
    resp = with_stock.post(
        "/positions",
        json={"ticker": "aapl", "shares": 10, "cost_per_share": 90, "cost_currency": "USD", "broker": "IB"},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["ticker"] == "AAPL"
    assert body["broker"] == "IB"
    assert body["id"] >= 1


def test_add_position_untracked_ticker_404(client, mock_yahoo_ok):
    resp = client.post(
        "/positions",
        json={"ticker": "TSLA", "shares": 1, "cost_per_share": 1, "cost_currency": "USD"},
    )
    assert resp.status_code == 404


def test_add_position_validation(with_stock):
    bad = {"ticker": "AAPL", "shares": -5, "cost_per_share": 90, "cost_currency": "USD"}
    assert with_stock.post("/positions", json=bad).status_code == 422
    bad = {"ticker": "AAPL", "shares": 5, "cost_per_share": 90, "cost_currency": "EUR"}
    assert with_stock.post("/positions", json=bad).status_code == 422


def test_list_and_delete_positions(with_stock):
    pid = with_stock.post(
        "/positions",
        json={"ticker": "AAPL", "shares": 10, "cost_per_share": 90, "cost_currency": "USD"},
    ).json()["id"]
    assert len(with_stock.get("/positions").json()["positions"]) == 1
    assert with_stock.delete(f"/positions/{pid}").status_code == 200
    assert with_stock.delete(f"/positions/{pid}").status_code == 404
    assert with_stock.get("/positions").json()["positions"] == []


def test_portfolio_returns_dual_currency_totals(with_stock):
    with_stock.post(
        "/positions",
        json={"ticker": "AAPL", "shares": 10, "cost_per_share": 90, "cost_currency": "USD"},
    )
    resp = with_stock.get("/portfolio")
    assert resp.status_code == 200
    body = resp.json()
    assert body["usdhkd"] == 7.8
    assert body["fx_fetched_at"]
    assert body["latest_price_date"] == "2026-04-10"  # 2026-01-01 + 99 days
    totals = body["totals"]
    # value: 10 * 199 = 1990 USD; cost: 900 USD
    assert totals["market_value"]["usd"] == 1990.0
    assert totals["market_value"]["hkd"] == 1990.0 * 7.8
    assert totals["pnl"]["usd"] == 1090.0


def test_portfolio_fetches_fx_when_missing_and_502_when_unavailable(client, monkeypatch):
    def raise_error():
        raise yahoo.YahooError("fx down")

    monkeypatch.setattr(yahoo, "fetch_usdhkd", raise_error)
    resp = client.get("/portfolio")
    assert resp.status_code == 502


def test_refresh_updates_prices_and_fx(with_stock, monkeypatch):
    def fresh_fetch(ticker):
        return {"name": f"{ticker} Inc", "currency": "USD", "closes": fake_closes(n=101)}

    monkeypatch.setattr(yahoo, "fetch_stock", fresh_fetch)
    monkeypatch.setattr(yahoo, "fetch_usdhkd", lambda: 7.75)
    resp = with_stock.post("/refresh")
    assert resp.status_code == 200
    body = resp.json()
    assert body["refreshed"] == ["AAPL"]
    assert body["errors"] == []
    assert body["usdhkd"] == 7.75
    stocks = with_stock.get("/stocks").json()["stocks"]
    assert stocks[0]["latest_close"] == 200.0  # 100 + 100*1


def test_refresh_reports_partial_failures(with_stock, monkeypatch):
    def broken_fetch(ticker):
        raise yahoo.YahooError("boom")

    monkeypatch.setattr(yahoo, "fetch_stock", broken_fetch)
    monkeypatch.setattr(yahoo, "fetch_usdhkd", lambda: 7.8)
    body = with_stock.post("/refresh").json()
    assert body["refreshed"] == []
    assert body["errors"][0]["ticker"] == "AAPL"
    assert body["fx_error"] is None
