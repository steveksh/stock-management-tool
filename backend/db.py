import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "local.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS stocks (
    ticker TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    currency TEXT NOT NULL,
    added_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS prices (
    ticker TEXT NOT NULL,
    date TEXT NOT NULL,
    close REAL NOT NULL,
    PRIMARY KEY (ticker, date)
);
CREATE TABLE IF NOT EXISTS predictions (
    ticker TEXT NOT NULL,
    date TEXT NOT NULL,
    predicted_close REAL NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (ticker, date)
);
CREATE TABLE IF NOT EXISTS positions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticker TEXT NOT NULL,
    shares REAL NOT NULL,
    cost_per_share REAL NOT NULL,
    cost_currency TEXT NOT NULL CHECK (cost_currency IN ('HKD', 'USD')),
    broker TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fx_rates (
    pair TEXT PRIMARY KEY,
    rate REAL NOT NULL,
    fetched_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS funds (
    key TEXT PRIMARY KEY,
    amount REAL NOT NULL,
    currency TEXT NOT NULL CHECK (currency IN ('HKD', 'USD')),
    updated_at TEXT NOT NULL
);
"""


def get_conn(db_path=DB_PATH):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(conn):
    conn.executescript(SCHEMA)
    # migrate pre-broker databases in place without touching existing rows
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(positions)")}
    if "broker" not in cols:
        conn.execute("ALTER TABLE positions ADD COLUMN broker TEXT NOT NULL DEFAULT ''")
    conn.commit()
