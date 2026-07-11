from datetime import datetime, timezone


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def stock_exists(conn, ticker):
    row = conn.execute("SELECT 1 FROM stocks WHERE ticker = ?", (ticker,)).fetchone()
    return row is not None


def add_stock(conn, ticker, name, currency):
    conn.execute(
        "INSERT INTO stocks (ticker, name, currency, added_at) VALUES (?, ?, ?, ?)",
        (ticker, name, currency, now_iso()),
    )
    conn.commit()


def delete_stock(conn, ticker):
    if not stock_exists(conn, ticker):
        return False
    conn.execute("DELETE FROM positions WHERE ticker = ?", (ticker,))
    conn.execute("DELETE FROM predictions WHERE ticker = ?", (ticker,))
    conn.execute("DELETE FROM prices WHERE ticker = ?", (ticker,))
    conn.execute("DELETE FROM stocks WHERE ticker = ?", (ticker,))
    conn.commit()
    return True


def list_stocks(conn):
    rows = conn.execute(
        """
        SELECT s.ticker, s.name, s.currency, s.added_at,
               p.close AS latest_close, p.date AS latest_date
        FROM stocks s
        LEFT JOIN prices p ON p.ticker = s.ticker
            AND p.date = (SELECT MAX(date) FROM prices WHERE ticker = s.ticker)
        ORDER BY s.ticker
        """
    ).fetchall()
    return [dict(r) for r in rows]


def save_prices(conn, ticker, closes):
    conn.executemany(
        "INSERT OR REPLACE INTO prices (ticker, date, close) VALUES (?, ?, ?)",
        [(ticker, d, c) for d, c in closes],
    )
    conn.commit()


def save_predictions(conn, ticker, preds):
    conn.execute("DELETE FROM predictions WHERE ticker = ?", (ticker,))
    created = now_iso()
    conn.executemany(
        "INSERT INTO predictions (ticker, date, predicted_close, created_at)"
        " VALUES (?, ?, ?, ?)",
        [(ticker, d, v, created) for d, v in preds],
    )
    conn.commit()


def get_history(conn, ticker):
    rows = conn.execute(
        "SELECT date, close FROM prices WHERE ticker = ? ORDER BY date", (ticker,)
    ).fetchall()
    return [dict(r) for r in rows]


def get_predictions(conn, ticker):
    rows = conn.execute(
        "SELECT date, predicted_close FROM predictions WHERE ticker = ? ORDER BY date",
        (ticker,),
    ).fetchall()
    return [dict(r) for r in rows]


def latest_close(conn, ticker):
    row = conn.execute(
        "SELECT date, close FROM prices WHERE ticker = ? ORDER BY date DESC LIMIT 1",
        (ticker,),
    ).fetchone()
    return (row["date"], row["close"]) if row else None


def add_position(conn, ticker, shares, cost_per_share, cost_currency, broker=""):
    cur = conn.execute(
        "INSERT INTO positions (ticker, shares, cost_per_share, cost_currency, broker, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (ticker, shares, cost_per_share, cost_currency, broker, now_iso()),
    )
    conn.commit()
    return cur.lastrowid


def list_positions(conn):
    rows = conn.execute(
        "SELECT id, ticker, shares, cost_per_share, cost_currency, broker, created_at"
        " FROM positions ORDER BY id"
    ).fetchall()
    return [dict(r) for r in rows]


def delete_position(conn, position_id):
    cur = conn.execute("DELETE FROM positions WHERE id = ?", (position_id,))
    conn.commit()
    return cur.rowcount > 0


def save_fx(conn, pair, rate):
    conn.execute(
        "INSERT OR REPLACE INTO fx_rates (pair, rate, fetched_at) VALUES (?, ?, ?)",
        (pair, rate, now_iso()),
    )
    conn.commit()


def get_fx(conn, pair):
    row = conn.execute(
        "SELECT pair, rate, fetched_at FROM fx_rates WHERE pair = ?", (pair,)
    ).fetchone()
    return dict(row) if row else None


def save_fund(conn, key, amount, currency):
    conn.execute(
        "INSERT OR REPLACE INTO funds (key, amount, currency, updated_at) VALUES (?, ?, ?, ?)",
        (key, amount, currency, now_iso()),
    )
    conn.commit()


def get_funds(conn):
    rows = conn.execute("SELECT key, amount, currency FROM funds").fetchall()
    return {r["key"]: {"amount": r["amount"], "currency": r["currency"]} for r in rows}


def latest_price_date(conn):
    row = conn.execute("SELECT MAX(date) AS d FROM prices").fetchone()
    return row["d"]
