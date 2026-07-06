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
