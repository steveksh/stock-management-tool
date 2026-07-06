def test_init_db_creates_all_tables(conn):
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
    ).fetchall()
    names = {r["name"] for r in rows}
    assert {"stocks", "prices", "predictions", "positions", "fx_rates"} <= names


def test_positions_rejects_bad_currency(conn):
    import sqlite3
    import pytest

    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO positions (ticker, shares, cost_per_share, cost_currency, created_at)"
            " VALUES ('AAPL', 1, 100, 'EUR', '2026-07-06T00:00:00+00:00')"
        )


def test_init_db_is_idempotent(conn):
    import db as dbmod

    dbmod.init_db(conn)  # second call must not raise


def test_init_db_migrates_pre_broker_positions_table(tmp_path):
    import db as dbmod

    c = dbmod.get_conn(tmp_path / "old.db")
    c.execute(
        "CREATE TABLE positions ("
        " id INTEGER PRIMARY KEY AUTOINCREMENT, ticker TEXT NOT NULL,"
        " shares REAL NOT NULL, cost_per_share REAL NOT NULL,"
        " cost_currency TEXT NOT NULL, created_at TEXT NOT NULL)"
    )
    c.execute(
        "INSERT INTO positions (ticker, shares, cost_per_share, cost_currency, created_at)"
        " VALUES ('AAPL', 10, 90, 'USD', '2026-07-06T00:00:00+00:00')"
    )
    dbmod.init_db(c)
    row = c.execute("SELECT ticker, broker FROM positions").fetchone()
    assert row["ticker"] == "AAPL"  # existing row preserved
    assert row["broker"] == ""  # new column backfilled with default
    c.close()
