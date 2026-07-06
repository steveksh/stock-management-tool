import store


def seed_stock(conn, ticker="AAPL", currency="USD"):
    store.add_stock(conn, ticker, f"{ticker} Inc", currency)
    store.save_prices(conn, ticker, [("2026-07-01", 100.0), ("2026-07-02", 102.0)])


def test_add_and_list_stocks(conn):
    seed_stock(conn)
    stocks = store.list_stocks(conn)
    assert len(stocks) == 1
    s = stocks[0]
    assert s["ticker"] == "AAPL"
    assert s["currency"] == "USD"
    assert s["latest_close"] == 102.0
    assert s["latest_date"] == "2026-07-02"


def test_stock_exists(conn):
    assert not store.stock_exists(conn, "AAPL")
    seed_stock(conn)
    assert store.stock_exists(conn, "AAPL")


def test_save_prices_is_upsert(conn):
    seed_stock(conn)
    store.save_prices(conn, "AAPL", [("2026-07-02", 103.0), ("2026-07-03", 104.0)])
    history = store.get_history(conn, "AAPL")
    assert [(h["date"], h["close"]) for h in history] == [
        ("2026-07-01", 100.0),
        ("2026-07-02", 103.0),
        ("2026-07-03", 104.0),
    ]


def test_save_predictions_replaces_previous(conn):
    seed_stock(conn)
    store.save_predictions(conn, "AAPL", [("2026-07-03", 105.0)])
    store.save_predictions(conn, "AAPL", [("2026-07-04", 106.0)])
    preds = store.get_predictions(conn, "AAPL")
    assert [(p["date"], p["predicted_close"]) for p in preds] == [("2026-07-04", 106.0)]


def test_latest_close(conn):
    assert store.latest_close(conn, "AAPL") is None
    seed_stock(conn)
    assert store.latest_close(conn, "AAPL") == ("2026-07-02", 102.0)


def test_positions_crud(conn):
    seed_stock(conn)
    pid = store.add_position(conn, "AAPL", 10, 95.0, "USD")
    positions = store.list_positions(conn)
    assert len(positions) == 1
    assert positions[0]["id"] == pid
    assert positions[0]["shares"] == 10
    assert positions[0]["cost_currency"] == "USD"
    assert store.delete_position(conn, pid) is True
    assert store.delete_position(conn, pid) is False
    assert store.list_positions(conn) == []


def test_delete_stock_cascades(conn):
    seed_stock(conn)
    store.save_predictions(conn, "AAPL", [("2026-07-03", 105.0)])
    store.add_position(conn, "AAPL", 5, 90.0, "HKD")
    assert store.delete_stock(conn, "AAPL") is True
    assert store.delete_stock(conn, "AAPL") is False
    assert store.list_stocks(conn) == []
    assert store.get_history(conn, "AAPL") == []
    assert store.get_predictions(conn, "AAPL") == []
    assert store.list_positions(conn) == []


def test_fx_upsert(conn):
    assert store.get_fx(conn, "USDHKD") is None
    store.save_fx(conn, "USDHKD", 7.80)
    store.save_fx(conn, "USDHKD", 7.85)
    fx = store.get_fx(conn, "USDHKD")
    assert fx["rate"] == 7.85
    assert fx["fetched_at"]


def test_latest_price_date(conn):
    assert store.latest_price_date(conn) is None
    seed_stock(conn)
    assert store.latest_price_date(conn) == "2026-07-02"
