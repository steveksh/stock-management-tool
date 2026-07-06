import pytest

import portfolio
import store

RATE = 7.8


def test_to_both_hkd():
    both = portfolio.to_both(780.0, "HKD", RATE)
    assert both == {"hkd": 780.0, "usd": 100.0}


def test_to_both_usd_and_unknown_currency():
    assert portfolio.to_both(100.0, "USD", RATE) == {"hkd": 780.0, "usd": 100.0}
    # non-HKD/USD currencies are treated as USD (documented assumption)
    assert portfolio.to_both(100.0, "JPY", RATE) == {"hkd": 780.0, "usd": 100.0}


@pytest.fixture
def seeded(conn):
    # USD stock: 10 shares @ cost 90 USD, now 100 USD
    store.add_stock(conn, "AAPL", "Apple", "USD")
    store.save_prices(conn, "AAPL", [("2026-07-02", 100.0)])
    store.add_position(conn, "AAPL", 10, 90.0, "USD")
    # HKD stock: 100 shares @ cost 39 HKD, now 78 HKD
    store.add_stock(conn, "0005.HK", "HSBC", "HKD")
    store.save_prices(conn, "0005.HK", [("2026-07-02", 78.0)])
    store.add_position(conn, "0005.HK", 100, 39.0, "HKD")
    return conn


def test_build_portfolio_totals(seeded):
    result = portfolio.build_portfolio(seeded, RATE)
    totals = result["totals"]
    # market: AAPL 1000 USD = 7800 HKD; HSBC 7800 HKD = 1000 USD
    assert totals["market_value"] == {"hkd": 15600.0, "usd": 2000.0}
    # cost: AAPL 900 USD = 7020 HKD; HSBC 3900 HKD = 500 USD
    assert totals["cost_basis"] == {"hkd": 10920.0, "usd": 1400.0}
    assert totals["pnl"] == {"hkd": 4680.0, "usd": 600.0}
    assert abs(totals["pnl_pct"]["usd"] - 600.0 / 1400.0) < 1e-9


def test_build_portfolio_position_rows(seeded):
    rows = portfolio.build_portfolio(seeded, RATE)["positions"]
    assert len(rows) == 2
    aapl = next(r for r in rows if r["ticker"] == "AAPL")
    assert aapl["latest_close"] == 100.0
    assert aapl["stock_currency"] == "USD"
    assert aapl["market_value"] == {"hkd": 7800.0, "usd": 1000.0}
    assert aapl["pnl"] == {"hkd": 780.0, "usd": 100.0}
    assert abs(aapl["pnl_pct"]["usd"] - 100.0 / 900.0) < 1e-9


def test_position_without_prices_has_zero_value(conn):
    store.add_stock(conn, "NEW", "New Co", "USD")
    store.add_position(conn, "NEW", 5, 10.0, "USD")
    result = portfolio.build_portfolio(conn, RATE)
    row = result["positions"][0]
    assert row["latest_close"] is None
    assert row["market_value"] == {"hkd": 0.0, "usd": 0.0}
    assert row["pnl"] == {"hkd": -390.0, "usd": -50.0}


def test_empty_portfolio(conn):
    result = portfolio.build_portfolio(conn, RATE)
    assert result["positions"] == []
    assert result["totals"]["market_value"] == {"hkd": 0.0, "usd": 0.0}
    assert result["totals"]["pnl_pct"] is None
