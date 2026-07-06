# Stock Management Tool Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A locally-run stock portfolio dashboard: FastAPI backend (SQLite `local.db`, Yahoo Finance data, 30-day linear forecast, live USD/HKD rate) plus a Node.js/Express frontend showing P&L tiles with an HKD/USD toggle, a positions table, and a per-stock price+forecast chart.

**Architecture:** `backend/` is a flat set of Python modules (`db.py`, `store.py`, `forecast.py`, `portfolio.py`, `yahoo.py`, `main.py`) run with `uvicorn main:app` from inside `backend/`. `frontend/` is an Express server serving a static single-page app (vanilla JS + Chart.js served from node_modules). The browser calls the backend directly at `http://localhost:8000`; CORS is open. No background jobs — data changes only on add-stock or the manual `POST /refresh`.

**Tech Stack:** Python 3.11+, FastAPI, uvicorn, yfinance, pytest, httpx (for TestClient); Node.js 18+, Express 4, Chart.js 4.

## Global Constraints

- Spec: `docs/superpowers/specs/2026-07-06-stock-management-tool-design.md`
- Database file lives at `backend/local.db`; tests must NEVER touch it (use tmp_path).
- `cost_currency` is restricted to exactly `HKD` or `USD`.
- FX pair key is exactly `USDHKD`; Yahoo symbol for it is `USDHKD=X`.
- Forecast: least-squares linear fit over the last 90 closes, extrapolated 30 calendar days.
- Stocks trading in currencies other than HKD/USD are treated as USD (documented assumption).
- All timestamps stored as UTC ISO-8601 strings; price/forecast dates as `YYYY-MM-DD` strings.
- Tests never hit the network: `yfinance`/`yahoo` module functions are always mocked.
- Run backend commands from inside `backend/` (imports are flat: `import db`, not `backend.db`).
- Windows environment: prefer forward-slash paths in commands; commands shown work in Git Bash.

---

### Task 1: Backend scaffold + database schema

**Files:**
- Create: `backend/requirements.txt`
- Create: `backend/db.py`
- Create: `backend/tests/conftest.py`
- Create: `backend/.gitignore`
- Test: `backend/tests/test_db.py`

**Interfaces:**
- Produces: `db.get_conn(db_path=DB_PATH) -> sqlite3.Connection` (row_factory=sqlite3.Row), `db.init_db(conn) -> None`, `db.DB_PATH` (Path to `backend/local.db`). Tables: `stocks(ticker PK, name, currency, added_at)`, `prices(ticker, date, close, PK(ticker,date))`, `predictions(ticker, date, predicted_close, created_at, PK(ticker,date))`, `positions(id PK AUTOINCREMENT, ticker, shares, cost_per_share, cost_currency CHECK IN ('HKD','USD'), created_at)`, `fx_rates(pair PK, rate, fetched_at)`.
- Produces (for all later test tasks): pytest fixture `conn` — a fresh initialized connection on a tmp_path database.

- [ ] **Step 1: Create scaffold files**

`backend/requirements.txt`:

```
fastapi
uvicorn[standard]
yfinance
pytest
httpx
```

`backend/.gitignore`:

```
__pycache__/
local.db
.pytest_cache/
```

`backend/tests/conftest.py`:

```python
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest

import db as dbmod


@pytest.fixture
def conn(tmp_path):
    c = dbmod.get_conn(tmp_path / "test.db")
    dbmod.init_db(c)
    yield c
    c.close()
```

- [ ] **Step 2: Install dependencies**

Run from `backend/`: `pip install -r requirements.txt`
Expected: installs without error.

- [ ] **Step 3: Write the failing test**

`backend/tests/test_db.py`:

```python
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
```

- [ ] **Step 4: Run test to verify it fails**

Run from `backend/`: `python -m pytest tests/test_db.py -v`
Expected: FAIL/ERROR with `ModuleNotFoundError: No module named 'db'` (or AttributeError).

- [ ] **Step 5: Write the implementation**

`backend/db.py`:

```python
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
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fx_rates (
    pair TEXT PRIMARY KEY,
    rate REAL NOT NULL,
    fetched_at TEXT NOT NULL
);
"""


def get_conn(db_path=DB_PATH):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(conn):
    conn.executescript(SCHEMA)
    conn.commit()
```

- [ ] **Step 6: Run test to verify it passes**

Run from `backend/`: `python -m pytest tests/test_db.py -v`
Expected: 3 PASSED.

- [ ] **Step 7: Commit**

```bash
git add backend/requirements.txt backend/.gitignore backend/db.py backend/tests/
git commit -m "feat: backend scaffold with SQLite schema"
```

---

### Task 2: Forecast module

**Files:**
- Create: `backend/forecast.py`
- Test: `backend/tests/test_forecast.py`

**Interfaces:**
- Produces: `forecast.linear_forecast(closes: list[tuple[str, float]], days_ahead: int = 30) -> list[tuple[str, float]]`. Input: chronologically ordered `(iso_date, close)` pairs; uses at most the last 90. Output: `days_ahead` consecutive calendar-day `(iso_date, predicted_close)` pairs starting the day after the last input date. Returns `[]` if fewer than 2 input points.

- [ ] **Step 1: Write the failing test**

`backend/tests/test_forecast.py`:

```python
from datetime import date, timedelta

from forecast import linear_forecast


def make_closes(n, start=100.0, step=1.0, first=date(2026, 1, 1)):
    return [
        ((first + timedelta(days=i)).isoformat(), start + step * i)
        for i in range(n)
    ]


def test_perfect_linear_trend_extrapolates_exactly():
    closes = make_closes(10)  # 100, 101, ... 109 ending 2026-01-10
    result = linear_forecast(closes, days_ahead=5)
    assert len(result) == 5
    assert result[0][0] == "2026-01-11"
    assert result[4][0] == "2026-01-15"
    assert abs(result[0][1] - 110.0) < 1e-9
    assert abs(result[4][1] - 114.0) < 1e-9


def test_uses_only_last_90_points():
    # 100 flat points then 90 rising: fit must ignore the flat prefix
    flat = make_closes(100, start=50.0, step=0.0)
    rising = make_closes(90, start=100.0, step=2.0, first=date(2026, 4, 11))
    result = linear_forecast(flat + rising, days_ahead=1)
    # last rising close is 100 + 2*89 = 278; next predicted = 280
    assert abs(result[0][1] - 280.0) < 1e-6


def test_default_horizon_is_30_days():
    assert len(linear_forecast(make_closes(90))) == 30


def test_too_few_points_returns_empty():
    assert linear_forecast(make_closes(1)) == []
    assert linear_forecast([]) == []
```

- [ ] **Step 2: Run test to verify it fails**

Run from `backend/`: `python -m pytest tests/test_forecast.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'forecast'`.

- [ ] **Step 3: Write the implementation**

`backend/forecast.py`:

```python
from datetime import date, timedelta

WINDOW = 90


def linear_forecast(closes, days_ahead=30):
    """Least-squares linear fit over the last WINDOW closes, extrapolated
    days_ahead calendar days past the final input date."""
    pts = closes[-WINDOW:]
    n = len(pts)
    if n < 2:
        return []
    xs = range(n)
    ys = [close for _, close in pts]
    mean_x = sum(xs) / n
    mean_y = sum(ys) / n
    denom = sum((x - mean_x) ** 2 for x in xs)
    slope = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys)) / denom
    intercept = mean_y - slope * mean_x
    last_date = date.fromisoformat(pts[-1][0])
    return [
        (
            (last_date + timedelta(days=i)).isoformat(),
            intercept + slope * (n - 1 + i),
        )
        for i in range(1, days_ahead + 1)
    ]
```

- [ ] **Step 4: Run test to verify it passes**

Run from `backend/`: `python -m pytest tests/test_forecast.py -v`
Expected: 4 PASSED.

- [ ] **Step 5: Commit**

```bash
git add backend/forecast.py backend/tests/test_forecast.py
git commit -m "feat: linear forecast model"
```

---

### Task 3: Store module (data access)

**Files:**
- Create: `backend/store.py`
- Test: `backend/tests/test_store.py`

**Interfaces:**
- Consumes: `db` fixture `conn` from Task 1.
- Produces (all take `conn` as first arg):
  - `now_iso() -> str` (UTC ISO-8601)
  - `stock_exists(conn, ticker: str) -> bool`
  - `add_stock(conn, ticker, name, currency) -> None`
  - `delete_stock(conn, ticker) -> bool` — also deletes its prices, predictions, positions; False if unknown
  - `list_stocks(conn) -> list[dict]` — `{ticker, name, currency, added_at, latest_close, latest_date}` (latest_* None if no prices)
  - `save_prices(conn, ticker, closes: list[tuple[str, float]]) -> None` (INSERT OR REPLACE)
  - `save_predictions(conn, ticker, preds: list[tuple[str, float]]) -> None` (deletes old rows for ticker first)
  - `get_history(conn, ticker) -> list[dict]` — `[{date, close}]` ordered by date
  - `get_predictions(conn, ticker) -> list[dict]` — `[{date, predicted_close}]` ordered by date
  - `latest_close(conn, ticker) -> tuple[str, float] | None`
  - `add_position(conn, ticker, shares, cost_per_share, cost_currency) -> int` (new row id)
  - `list_positions(conn) -> list[dict]` — `{id, ticker, shares, cost_per_share, cost_currency, created_at}`
  - `delete_position(conn, position_id: int) -> bool`
  - `save_fx(conn, pair, rate) -> None` (upsert)
  - `get_fx(conn, pair) -> dict | None` — `{pair, rate, fetched_at}`
  - `latest_price_date(conn) -> str | None` — max date across all prices

- [ ] **Step 1: Write the failing test**

`backend/tests/test_store.py`:

```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run from `backend/`: `python -m pytest tests/test_store.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'store'`.

- [ ] **Step 3: Write the implementation**

`backend/store.py`:

```python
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


def add_position(conn, ticker, shares, cost_per_share, cost_currency):
    cur = conn.execute(
        "INSERT INTO positions (ticker, shares, cost_per_share, cost_currency, created_at)"
        " VALUES (?, ?, ?, ?, ?)",
        (ticker, shares, cost_per_share, cost_currency, now_iso()),
    )
    conn.commit()
    return cur.lastrowid


def list_positions(conn):
    rows = conn.execute(
        "SELECT id, ticker, shares, cost_per_share, cost_currency, created_at"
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


def latest_price_date(conn):
    row = conn.execute("SELECT MAX(date) AS d FROM prices").fetchone()
    return row["d"]
```

- [ ] **Step 4: Run test to verify it passes**

Run from `backend/`: `python -m pytest tests/test_store.py -v`
Expected: 9 PASSED.

- [ ] **Step 5: Commit**

```bash
git add backend/store.py backend/tests/test_store.py
git commit -m "feat: store module for all local.db access"
```

---

### Task 4: Portfolio math (dual-currency P&L)

**Files:**
- Create: `backend/portfolio.py`
- Test: `backend/tests/test_portfolio.py`

**Interfaces:**
- Consumes: `store.list_positions`, `store.latest_close`, `store.list_stocks` (Task 3).
- Produces:
  - `portfolio.to_both(amount: float, currency: str, usdhkd: float) -> dict` — `{"hkd": float, "usd": float}`. HKD passes through to hkd, divides by rate for usd; anything else is treated as USD.
  - `portfolio.build_portfolio(conn, usdhkd: float) -> dict` — `{"totals": {"market_value": both, "cost_basis": both, "pnl": both, "pnl_pct": both-or-None}, "positions": [row]}` where each row is `{id, ticker, name, shares, cost_per_share, cost_currency, stock_currency, latest_close, market_value: both, cost_basis: both, pnl: both, pnl_pct: both}`. Positions whose ticker has no prices get `latest_close: None` and zero market value. `pnl_pct` values are fractions (0.05 = 5%), `None` when cost basis is 0.

- [ ] **Step 1: Write the failing test**

`backend/tests/test_portfolio.py`:

```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run from `backend/`: `python -m pytest tests/test_portfolio.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'portfolio'`.

- [ ] **Step 3: Write the implementation**

`backend/portfolio.py`:

```python
import store


def to_both(amount, currency, usdhkd):
    """Express an amount in both HKD and USD. Non-HKD currencies are
    treated as USD (documented simplification)."""
    if currency == "HKD":
        return {"hkd": amount, "usd": amount / usdhkd}
    return {"hkd": amount * usdhkd, "usd": amount}


def _zero():
    return {"hkd": 0.0, "usd": 0.0}


def _add(a, b):
    return {"hkd": a["hkd"] + b["hkd"], "usd": a["usd"] + b["usd"]}


def _sub(a, b):
    return {"hkd": a["hkd"] - b["hkd"], "usd": a["usd"] - b["usd"]}


def _pct(pnl, cost):
    if cost["hkd"] == 0 or cost["usd"] == 0:
        return None
    return {"hkd": pnl["hkd"] / cost["hkd"], "usd": pnl["usd"] / cost["usd"]}


def build_portfolio(conn, usdhkd):
    stocks = {s["ticker"]: s for s in store.list_stocks(conn)}
    rows = []
    total_value, total_cost = _zero(), _zero()
    for pos in store.list_positions(conn):
        stock = stocks.get(pos["ticker"], {})
        stock_currency = stock.get("currency", "USD")
        latest = store.latest_close(conn, pos["ticker"])
        close = latest[1] if latest else None
        value = (
            to_both(pos["shares"] * close, stock_currency, usdhkd)
            if close is not None
            else _zero()
        )
        cost = to_both(
            pos["shares"] * pos["cost_per_share"], pos["cost_currency"], usdhkd
        )
        pnl = _sub(value, cost)
        rows.append(
            {
                "id": pos["id"],
                "ticker": pos["ticker"],
                "name": stock.get("name", pos["ticker"]),
                "shares": pos["shares"],
                "cost_per_share": pos["cost_per_share"],
                "cost_currency": pos["cost_currency"],
                "stock_currency": stock_currency,
                "latest_close": close,
                "market_value": value,
                "cost_basis": cost,
                "pnl": pnl,
                "pnl_pct": _pct(pnl, cost),
            }
        )
        total_value = _add(total_value, value)
        total_cost = _add(total_cost, cost)
    total_pnl = _sub(total_value, total_cost)
    return {
        "totals": {
            "market_value": total_value,
            "cost_basis": total_cost,
            "pnl": total_pnl,
            "pnl_pct": _pct(total_pnl, total_cost),
        },
        "positions": rows,
    }
```

- [ ] **Step 4: Run test to verify it passes**

Run from `backend/`: `python -m pytest tests/test_portfolio.py -v`
Expected: 6 PASSED.

- [ ] **Step 5: Commit**

```bash
git add backend/portfolio.py backend/tests/test_portfolio.py
git commit -m "feat: dual-currency portfolio math"
```

---

### Task 5: Yahoo Finance wrapper

**Files:**
- Create: `backend/yahoo.py`
- Test: `backend/tests/test_yahoo.py`

**Interfaces:**
- Produces:
  - `yahoo.TickerNotFound(Exception)` and `yahoo.YahooError(Exception)`
  - `yahoo.fetch_stock(ticker: str) -> dict` — `{"name": str, "currency": str, "closes": list[tuple[str, float]]}` (1y daily history). Raises `TickerNotFound` when Yahoo returns no history; wraps other failures in `YahooError`.
  - `yahoo.fetch_usdhkd() -> float` — latest `USDHKD=X` close; raises `YahooError` on failure.
- Tests mock `yfinance.Ticker`, never the network.

- [ ] **Step 1: Write the failing test**

`backend/tests/test_yahoo.py`:

```python
import pandas as pd
import pytest

import yahoo


class FakeTicker:
    def __init__(self, hist, info=None, raise_on_history=False):
        self._hist = hist
        self.info = info or {}
        self._raise = raise_on_history

    def history(self, **kwargs):
        if self._raise:
            raise ConnectionError("network down")
        return self._hist


def make_hist(closes, start="2026-01-01"):
    idx = pd.date_range(start=start, periods=len(closes), freq="D")
    return pd.DataFrame({"Close": closes}, index=idx)


def test_fetch_stock_returns_metadata_and_closes(monkeypatch):
    fake = FakeTicker(make_hist([100.0, 101.5]), info={"shortName": "Apple Inc.", "currency": "USD"})
    monkeypatch.setattr(yahoo.yf, "Ticker", lambda symbol: fake)
    result = yahoo.fetch_stock("AAPL")
    assert result["name"] == "Apple Inc."
    assert result["currency"] == "USD"
    assert result["closes"] == [("2026-01-01", 100.0), ("2026-01-02", 101.5)]


def test_fetch_stock_unknown_ticker_raises(monkeypatch):
    fake = FakeTicker(pd.DataFrame())
    monkeypatch.setattr(yahoo.yf, "Ticker", lambda symbol: fake)
    with pytest.raises(yahoo.TickerNotFound):
        yahoo.fetch_stock("NOTREAL")


def test_fetch_stock_network_error_wrapped(monkeypatch):
    fake = FakeTicker(pd.DataFrame(), raise_on_history=True)
    monkeypatch.setattr(yahoo.yf, "Ticker", lambda symbol: fake)
    with pytest.raises(yahoo.YahooError):
        yahoo.fetch_stock("AAPL")


def test_fetch_stock_defaults_when_info_missing(monkeypatch):
    fake = FakeTicker(make_hist([50.0]), info={})
    monkeypatch.setattr(yahoo.yf, "Ticker", lambda symbol: fake)
    result = yahoo.fetch_stock("MYSTERY")
    assert result["name"] == "MYSTERY"
    assert result["currency"] == "USD"


def test_fetch_usdhkd(monkeypatch):
    fake = FakeTicker(make_hist([7.79, 7.81]))
    monkeypatch.setattr(yahoo.yf, "Ticker", lambda symbol: fake)
    assert yahoo.fetch_usdhkd() == 7.81


def test_fetch_usdhkd_failure_raises(monkeypatch):
    fake = FakeTicker(pd.DataFrame())
    monkeypatch.setattr(yahoo.yf, "Ticker", lambda symbol: fake)
    with pytest.raises(yahoo.YahooError):
        yahoo.fetch_usdhkd()
```

- [ ] **Step 2: Run test to verify it fails**

Run from `backend/`: `python -m pytest tests/test_yahoo.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'yahoo'`.

- [ ] **Step 3: Write the implementation**

`backend/yahoo.py`:

```python
import yfinance as yf


class TickerNotFound(Exception):
    pass


class YahooError(Exception):
    pass


def fetch_stock(ticker):
    t = yf.Ticker(ticker)
    try:
        hist = t.history(period="1y", interval="1d")
    except TickerNotFound:
        raise
    except Exception as exc:
        raise YahooError(f"Yahoo Finance request failed for '{ticker}': {exc}") from exc
    if hist.empty:
        raise TickerNotFound(f"No Yahoo Finance data for ticker '{ticker}'")
    try:
        info = t.info or {}
    except Exception:
        info = {}
    name = info.get("shortName") or info.get("longName") or ticker
    currency = info.get("currency") or "USD"
    closes = [
        (idx.date().isoformat(), float(close))
        for idx, close in hist["Close"].items()
    ]
    return {"name": name, "currency": currency, "closes": closes}


def fetch_usdhkd():
    try:
        hist = yf.Ticker("USDHKD=X").history(period="5d", interval="1d")
    except Exception as exc:
        raise YahooError(f"Could not fetch USD/HKD rate: {exc}") from exc
    if hist.empty:
        raise YahooError("Could not fetch USD/HKD rate: no data returned")
    return float(hist["Close"].iloc[-1])
```

- [ ] **Step 4: Run test to verify it passes**

Run from `backend/`: `python -m pytest tests/test_yahoo.py -v`
Expected: 6 PASSED.

- [ ] **Step 5: Commit**

```bash
git add backend/yahoo.py backend/tests/test_yahoo.py
git commit -m "feat: yahoo finance wrapper with error mapping"
```

---

### Task 6: FastAPI app — stocks endpoints

**Files:**
- Create: `backend/main.py`
- Test: `backend/tests/test_api_stocks.py`

**Interfaces:**
- Consumes: everything from Tasks 1–5.
- Produces: FastAPI `app` in `main.py` with CORS open, dependency `main.get_db` (yields an initialized connection to `db.DB_PATH`), and endpoints:
  - `POST /stocks` body `{"ticker": str}` → 201 `{ticker, name, currency, prices_saved: int, forecast_days: int}`; 409 if already tracked; 404 unknown ticker; 502 Yahoo failure. Ticker is upper-cased and stripped.
  - `GET /stocks` → 200 `{"stocks": [list_stocks rows]}`
  - `DELETE /stocks/{ticker}` → 200 `{"deleted": ticker}`; 404 if unknown.
  - `GET /stocks/{ticker}/series` → 200 `{ticker, currency, history: [{date, close}], forecast: [{date, predicted_close}]}`; 404 if unknown.
- Produces (for later test tasks): pytest fixture `client` in `backend/tests/conftest.py` — TestClient with `get_db` overridden to a per-test tmp database. Error bodies use FastAPI's default `{"detail": "..."}` shape.

- [ ] **Step 1: Add the `client` fixture to conftest**

Append to `backend/tests/conftest.py`:

```python
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path):
    import main

    db_file = tmp_path / "api.db"

    def override_get_db():
        c = dbmod.get_conn(db_file)
        dbmod.init_db(c)
        try:
            yield c
        finally:
            c.close()

    main.app.dependency_overrides[main.get_db] = override_get_db
    with TestClient(main.app) as tc:
        yield tc
    main.app.dependency_overrides.clear()
```

- [ ] **Step 2: Write the failing test**

`backend/tests/test_api_stocks.py`:

```python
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
```

- [ ] **Step 3: Run test to verify it fails**

Run from `backend/`: `python -m pytest tests/test_api_stocks.py -v`
Expected: ERROR with `ModuleNotFoundError: No module named 'main'`.

- [ ] **Step 4: Write the implementation**

`backend/main.py`:

```python
from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

import db
import forecast
import portfolio
import store
import yahoo

app = FastAPI(title="Stock Management API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

FORECAST_DAYS = 30
FX_PAIR = "USDHKD"


def get_db():
    conn = db.get_conn()
    db.init_db(conn)
    try:
        yield conn
    finally:
        conn.close()


class AddStockRequest(BaseModel):
    ticker: str = Field(min_length=1)


def _fetch_and_save(conn, ticker):
    """Fetch history from Yahoo, save prices, recompute + save forecast."""
    data = yahoo.fetch_stock(ticker)
    store.save_prices(conn, ticker, data["closes"])
    store.save_predictions(
        conn, ticker, forecast.linear_forecast(data["closes"], FORECAST_DAYS)
    )
    return data


@app.post("/stocks", status_code=201)
def add_stock(body: AddStockRequest, conn=Depends(get_db)):
    ticker = body.ticker.strip().upper()
    if not ticker:
        raise HTTPException(422, detail="Ticker must not be blank")
    if store.stock_exists(conn, ticker):
        raise HTTPException(409, detail=f"'{ticker}' is already tracked")
    try:
        data = _fetch_and_save(conn, ticker)
    except yahoo.TickerNotFound as exc:
        raise HTTPException(404, detail=str(exc))
    except yahoo.YahooError as exc:
        raise HTTPException(502, detail=str(exc))
    store.add_stock(conn, ticker, data["name"], data["currency"])
    return {
        "ticker": ticker,
        "name": data["name"],
        "currency": data["currency"],
        "prices_saved": len(data["closes"]),
        "forecast_days": FORECAST_DAYS,
    }


@app.get("/stocks")
def list_stocks(conn=Depends(get_db)):
    return {"stocks": store.list_stocks(conn)}


@app.delete("/stocks/{ticker}")
def delete_stock(ticker: str, conn=Depends(get_db)):
    if not store.delete_stock(conn, ticker.upper()):
        raise HTTPException(404, detail=f"'{ticker}' is not tracked")
    return {"deleted": ticker.upper()}


@app.get("/stocks/{ticker}/series")
def stock_series(ticker: str, conn=Depends(get_db)):
    ticker = ticker.upper()
    row = conn.execute(
        "SELECT currency FROM stocks WHERE ticker = ?", (ticker,)
    ).fetchone()
    if row is None:
        raise HTTPException(404, detail=f"'{ticker}' is not tracked")
    return {
        "ticker": ticker,
        "currency": row["currency"],
        "history": store.get_history(conn, ticker),
        "forecast": store.get_predictions(conn, ticker),
    }
```

- [ ] **Step 5: Run tests to verify they pass**

Run from `backend/`: `python -m pytest tests/test_api_stocks.py -v`
Expected: 8 PASSED. Then run the full suite: `python -m pytest -v` — all PASSED.

- [ ] **Step 6: Commit**

```bash
git add backend/main.py backend/tests/conftest.py backend/tests/test_api_stocks.py
git commit -m "feat: stocks API endpoints (add, list, delete, series)"
```

---

### Task 7: FastAPI app — positions, portfolio, refresh endpoints

**Files:**
- Modify: `backend/main.py` (append endpoints)
- Test: `backend/tests/test_api_portfolio.py`

**Interfaces:**
- Consumes: `client` fixture, `portfolio.build_portfolio`, `store` FX helpers, `yahoo.fetch_usdhkd`.
- Produces endpoints:
  - `POST /positions` body `{"ticker", "shares" > 0, "cost_per_share" > 0, "cost_currency": "HKD"|"USD"}` → 201 `{id, ticker, shares, cost_per_share, cost_currency}`; 404 if ticker not tracked; 422 on validation failure.
  - `GET /positions` → 200 `{"positions": [store rows]}`
  - `DELETE /positions/{id}` → 200 `{"deleted": id}`; 404 if unknown.
  - `GET /portfolio` → 200 `build_portfolio` result plus `{"usdhkd": float, "fx_fetched_at": str, "latest_price_date": str|None}`. If no FX stored yet, fetches and stores it on the fly; 502 if that fails.
  - `POST /refresh` → 200 `{"refreshed": [tickers], "errors": [{"ticker", "error"}], "usdhkd": float|None, "fx_error": str|None}` — refreshes every stock's prices+forecast and the FX rate; partial failures reported, not fatal.

- [ ] **Step 1: Write the failing test**

`backend/tests/test_api_portfolio.py`:

```python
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
        json={"ticker": "aapl", "shares": 10, "cost_per_share": 90, "cost_currency": "USD"},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["ticker"] == "AAPL"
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
```

- [ ] **Step 2: Run test to verify it fails**

Run from `backend/`: `python -m pytest tests/test_api_portfolio.py -v`
Expected: FAILs with 404/405 (endpoints don't exist yet).

- [ ] **Step 3: Append the implementation to `backend/main.py`**

Add at the top with the other imports: `from typing import Literal`.
Append at the bottom of `backend/main.py`:

```python
class AddPositionRequest(BaseModel):
    ticker: str = Field(min_length=1)
    shares: float = Field(gt=0)
    cost_per_share: float = Field(gt=0)
    cost_currency: Literal["HKD", "USD"]


@app.post("/positions", status_code=201)
def add_position(body: AddPositionRequest, conn=Depends(get_db)):
    ticker = body.ticker.strip().upper()
    if not store.stock_exists(conn, ticker):
        raise HTTPException(404, detail=f"'{ticker}' is not tracked; add the stock first")
    pos_id = store.add_position(
        conn, ticker, body.shares, body.cost_per_share, body.cost_currency
    )
    return {
        "id": pos_id,
        "ticker": ticker,
        "shares": body.shares,
        "cost_per_share": body.cost_per_share,
        "cost_currency": body.cost_currency,
    }


@app.get("/positions")
def list_positions(conn=Depends(get_db)):
    return {"positions": store.list_positions(conn)}


@app.delete("/positions/{position_id}")
def delete_position(position_id: int, conn=Depends(get_db)):
    if not store.delete_position(conn, position_id):
        raise HTTPException(404, detail=f"No position with id {position_id}")
    return {"deleted": position_id}


def _get_or_fetch_fx(conn):
    fx = store.get_fx(conn, FX_PAIR)
    if fx is None:
        try:
            store.save_fx(conn, FX_PAIR, yahoo.fetch_usdhkd())
        except yahoo.YahooError as exc:
            raise HTTPException(502, detail=str(exc))
        fx = store.get_fx(conn, FX_PAIR)
    return fx


@app.get("/portfolio")
def get_portfolio(conn=Depends(get_db)):
    fx = _get_or_fetch_fx(conn)
    result = portfolio.build_portfolio(conn, fx["rate"])
    result["usdhkd"] = fx["rate"]
    result["fx_fetched_at"] = fx["fetched_at"]
    result["latest_price_date"] = store.latest_price_date(conn)
    return result


@app.post("/refresh")
def refresh(conn=Depends(get_db)):
    refreshed, errors = [], []
    for stock in store.list_stocks(conn):
        try:
            _fetch_and_save(conn, stock["ticker"])
            refreshed.append(stock["ticker"])
        except (yahoo.TickerNotFound, yahoo.YahooError) as exc:
            errors.append({"ticker": stock["ticker"], "error": str(exc)})
    usdhkd, fx_error = None, None
    try:
        usdhkd = yahoo.fetch_usdhkd()
        store.save_fx(conn, FX_PAIR, usdhkd)
    except yahoo.YahooError as exc:
        fx_error = str(exc)
    return {
        "refreshed": refreshed,
        "errors": errors,
        "usdhkd": usdhkd,
        "fx_error": fx_error,
    }
```

- [ ] **Step 4: Run tests to verify they pass**

Run from `backend/`: `python -m pytest -v`
Expected: entire backend suite PASSED (Tasks 1–7 tests).

- [ ] **Step 5: Smoke-run the server**

Run from `backend/`: `uvicorn main:app --port 8000` (then Ctrl-C after checking).
Expected: starts cleanly; `curl http://localhost:8000/stocks` returns `{"stocks":[]}`.

- [ ] **Step 6: Commit**

```bash
git add backend/main.py backend/tests/test_api_portfolio.py
git commit -m "feat: positions, portfolio, and refresh API endpoints"
```

---

### Task 8: Frontend scaffold (Express server + page shell + styles)

**Files:**
- Create: `frontend/package.json`
- Create: `frontend/server.js`
- Create: `frontend/.gitignore`
- Create: `frontend/public/index.html`
- Create: `frontend/public/style.css`
- Create: `frontend/public/app.js` (placeholder, filled in Task 9)

**Interfaces:**
- Produces: `node server.js` serves the dashboard at `http://localhost:3000`, with Chart.js UMD available at `/vendor/chart.umd.js`. Element IDs consumed by Task 9's `app.js`: `currency-toggle`, `tile-value`, `tile-cost`, `tile-pnl`, `tile-pnl-pct`, `last-refreshed`, `refresh-btn`, `ticker-input`, `add-ticker-btn`, `ticker-error`, `positions-body`, `pos-ticker`, `pos-shares`, `pos-cost`, `pos-currency`, `add-position-btn`, `position-error`, `chart-title`, `chart-canvas`, `toast`.

- [ ] **Step 1: Create the package and server**

`frontend/package.json`:

```json
{
  "name": "stock-management-frontend",
  "version": "1.0.0",
  "private": true,
  "description": "Dashboard UI for the stock management tool",
  "main": "server.js",
  "scripts": {
    "start": "node server.js"
  },
  "dependencies": {
    "chart.js": "^4.4.0",
    "express": "^4.19.0"
  }
}
```

`frontend/.gitignore`:

```
node_modules/
```

`frontend/server.js`:

```js
const express = require("express");
const path = require("path");

const app = express();

app.use(
  "/vendor",
  express.static(path.join(__dirname, "node_modules", "chart.js", "dist"))
);
app.use(express.static(path.join(__dirname, "public")));

const PORT = process.env.PORT || 3000;
app.listen(PORT, () => {
  console.log(`Stock dashboard running at http://localhost:${PORT}`);
});
```

- [ ] **Step 2: Create the page shell**

`frontend/public/index.html`:

```html
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Stock Dashboard</title>
  <link rel="stylesheet" href="style.css" />
</head>
<body>
  <header>
    <h1>Stock Dashboard</h1>
    <div class="header-controls">
      <span id="last-refreshed" class="muted"></span>
      <button id="refresh-btn">Refresh</button>
      <div class="toggle" id="currency-toggle">
        <button data-currency="HKD" class="active">HKD</button>
        <button data-currency="USD">USD</button>
      </div>
    </div>
  </header>

  <section class="tiles">
    <div class="tile">
      <div class="tile-label">Market Value</div>
      <div class="tile-value" id="tile-value">–</div>
    </div>
    <div class="tile">
      <div class="tile-label">Cost Basis</div>
      <div class="tile-value" id="tile-cost">–</div>
    </div>
    <div class="tile">
      <div class="tile-label">Unrealized P&amp;L</div>
      <div class="tile-value" id="tile-pnl">–</div>
    </div>
    <div class="tile">
      <div class="tile-label">P&amp;L %</div>
      <div class="tile-value" id="tile-pnl-pct">–</div>
    </div>
  </section>

  <section class="panel">
    <h2>Add Stock</h2>
    <div class="form-row">
      <input id="ticker-input" placeholder="Ticker e.g. AAPL or 0005.HK" />
      <button id="add-ticker-btn">Add</button>
      <span id="ticker-error" class="error"></span>
    </div>
  </section>

  <section class="panel">
    <h2>Positions</h2>
    <div class="form-row">
      <input id="pos-ticker" placeholder="Ticker" />
      <input id="pos-shares" type="number" min="0" step="any" placeholder="Shares" />
      <input id="pos-cost" type="number" min="0" step="any" placeholder="Cost / share" />
      <select id="pos-currency">
        <option value="HKD">HKD</option>
        <option value="USD">USD</option>
      </select>
      <button id="add-position-btn">Add Position</button>
      <span id="position-error" class="error"></span>
    </div>
    <table>
      <thead>
        <tr>
          <th>Ticker</th><th>Name</th><th>Shares</th><th>Cost/Share</th>
          <th>Last Close</th><th>Market Value</th><th>P&amp;L</th><th>P&amp;L %</th><th></th>
        </tr>
      </thead>
      <tbody id="positions-body"></tbody>
    </table>
  </section>

  <section class="panel">
    <h2 id="chart-title">Price &amp; Forecast — click a ticker above</h2>
    <div class="chart-wrap"><canvas id="chart-canvas"></canvas></div>
  </section>

  <div id="toast" class="toast hidden"></div>

  <script src="/vendor/chart.umd.js"></script>
  <script src="app.js"></script>
</body>
</html>
```

- [ ] **Step 3: Create the stylesheet**

`frontend/public/style.css`:

```css
* { box-sizing: border-box; margin: 0; padding: 0; }
body {
  font-family: "Segoe UI", system-ui, sans-serif;
  background: #f4f6f9;
  color: #1c2733;
  padding: 1.5rem;
  max-width: 1100px;
  margin: 0 auto;
}
header {
  display: flex; justify-content: space-between; align-items: center;
  flex-wrap: wrap; gap: 0.75rem; margin-bottom: 1.25rem;
}
h1 { font-size: 1.5rem; }
h2 { font-size: 1.05rem; margin-bottom: 0.75rem; }
.header-controls { display: flex; align-items: center; gap: 0.75rem; }
.muted { color: #6b7a8c; font-size: 0.85rem; }
button {
  background: #2456a6; color: #fff; border: 0; border-radius: 6px;
  padding: 0.5rem 1rem; font-size: 0.9rem; cursor: pointer;
}
button:hover { background: #1c4485; }
button:disabled { background: #9db1cc; cursor: wait; }
.toggle { display: inline-flex; border: 1px solid #2456a6; border-radius: 6px; overflow: hidden; }
.toggle button { background: #fff; color: #2456a6; border-radius: 0; padding: 0.4rem 0.9rem; }
.toggle button.active { background: #2456a6; color: #fff; }
.tiles {
  display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 1rem; margin-bottom: 1.25rem;
}
.tile { background: #fff; border-radius: 10px; padding: 1rem 1.25rem; box-shadow: 0 1px 3px rgba(20,40,70,0.08); }
.tile-label { font-size: 0.8rem; text-transform: uppercase; letter-spacing: 0.04em; color: #6b7a8c; }
.tile-value { font-size: 1.45rem; font-weight: 600; margin-top: 0.35rem; }
.tile-value.gain { color: #147a3d; }
.tile-value.loss { color: #b3261e; }
.panel { background: #fff; border-radius: 10px; padding: 1.25rem; box-shadow: 0 1px 3px rgba(20,40,70,0.08); margin-bottom: 1.25rem; }
.form-row { display: flex; gap: 0.5rem; align-items: center; flex-wrap: wrap; }
input, select { padding: 0.5rem 0.6rem; border: 1px solid #c6d0dc; border-radius: 6px; font-size: 0.9rem; }
.error { color: #b3261e; font-size: 0.85rem; }
table { width: 100%; border-collapse: collapse; margin-top: 1rem; font-size: 0.9rem; }
th, td { text-align: right; padding: 0.5rem 0.6rem; border-bottom: 1px solid #e4e9f0; }
th:first-child, td:first-child, th:nth-child(2), td:nth-child(2) { text-align: left; }
tbody tr { cursor: pointer; }
tbody tr:hover { background: #eef3fa; }
td.gain { color: #147a3d; }
td.loss { color: #b3261e; }
.link-btn { background: none; border: 0; color: #b3261e; cursor: pointer; padding: 0.15rem 0.4rem; font-size: 0.85rem; }
.chart-wrap { position: relative; height: 360px; }
.toast {
  position: fixed; bottom: 1.5rem; left: 50%; transform: translateX(-50%);
  background: #1c2733; color: #fff; padding: 0.65rem 1.2rem; border-radius: 8px;
  font-size: 0.9rem; box-shadow: 0 4px 12px rgba(0,0,0,0.25); z-index: 10;
}
.toast.error { background: #b3261e; }
.toast.hidden { display: none; }
```

- [ ] **Step 4: Create the app.js placeholder**

`frontend/public/app.js`:

```js
console.log("app.js loaded — dashboard logic arrives in the next task");
```

- [ ] **Step 5: Install and verify**

Run from `frontend/`: `npm install`, then `node server.js` (in background or second terminal).
Verify: `curl -s -o /dev/null -w "%{http_code}" http://localhost:3000/` prints `200`, and `curl -s -o /dev/null -w "%{http_code}" http://localhost:3000/vendor/chart.umd.js` prints `200`. Stop the server.

- [ ] **Step 6: Commit**

```bash
git add frontend/package.json frontend/package-lock.json frontend/.gitignore frontend/server.js frontend/public/
git commit -m "feat: frontend scaffold - express server, page shell, styles"
```

---

### Task 9: Frontend dashboard logic + chart

**Files:**
- Modify: `frontend/public/app.js` (replace placeholder entirely)

**Interfaces:**
- Consumes: backend API at `http://localhost:8000` (endpoints from Tasks 6–7); element IDs from Task 8; global `Chart` from `/vendor/chart.umd.js`.
- Produces: the complete dashboard behavior — load portfolio/tiles, HKD/USD toggle, add ticker, add/delete positions, per-stock chart with dashed forecast, manual refresh, toasts.

- [ ] **Step 1: Write the full dashboard logic**

Replace `frontend/public/app.js` with:

```js
const API = "http://localhost:8000";

const state = {
  currency: "HKD", // display currency: "HKD" | "USD"
  portfolio: null,
  selectedTicker: null,
  chart: null,
};

const $ = (id) => document.getElementById(id);

// ---------- formatting ----------

function fmtMoney(both) {
  if (!both) return "–";
  const value = state.currency === "HKD" ? both.hkd : both.usd;
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: state.currency,
    maximumFractionDigits: 2,
  }).format(value);
}

function fmtPct(both) {
  if (!both) return "–";
  const value = state.currency === "HKD" ? both.hkd : both.usd;
  return `${(value * 100).toFixed(2)}%`;
}

function gainLossClass(both) {
  if (!both) return "";
  const value = state.currency === "HKD" ? both.hkd : both.usd;
  return value > 0 ? "gain" : value < 0 ? "loss" : "";
}

// ---------- api ----------

async function api(path, options = {}) {
  let resp;
  try {
    resp = await fetch(API + path, {
      headers: { "Content-Type": "application/json" },
      ...options,
    });
  } catch (err) {
    throw new Error("Backend unreachable — is FastAPI running on :8000?");
  }
  const body = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    throw new Error(body.detail || `Request failed (${resp.status})`);
  }
  return body;
}

// ---------- toast ----------

let toastTimer;
function toast(message, isError = false) {
  const el = $("toast");
  el.textContent = message;
  el.className = `toast${isError ? " error" : ""}`;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add("hidden"), 4000);
}

// ---------- rendering ----------

function renderTiles() {
  const p = state.portfolio;
  if (!p) return;
  $("tile-value").textContent = fmtMoney(p.totals.market_value);
  $("tile-cost").textContent = fmtMoney(p.totals.cost_basis);
  const pnlEl = $("tile-pnl");
  pnlEl.textContent = fmtMoney(p.totals.pnl);
  pnlEl.className = `tile-value ${gainLossClass(p.totals.pnl)}`;
  const pctEl = $("tile-pnl-pct");
  pctEl.textContent = fmtPct(p.totals.pnl_pct);
  pctEl.className = `tile-value ${gainLossClass(p.totals.pnl)}`;
  const fxTime = p.fx_fetched_at ? new Date(p.fx_fetched_at).toLocaleString() : "never";
  $("last-refreshed").textContent =
    `USD/HKD ${p.usdhkd.toFixed(4)} · prices to ${p.latest_price_date || "n/a"} · FX fetched ${fxTime}`;
}

function renderPositions() {
  const tbody = $("positions-body");
  tbody.innerHTML = "";
  const rows = state.portfolio ? state.portfolio.positions : [];
  for (const row of rows) {
    const tr = document.createElement("tr");
    const close =
      row.latest_close === null
        ? "–"
        : `${row.latest_close.toFixed(2)} ${row.stock_currency}`;
    tr.innerHTML = `
      <td>${row.ticker}</td>
      <td>${row.name}</td>
      <td>${row.shares}</td>
      <td>${row.cost_per_share.toFixed(2)} ${row.cost_currency}</td>
      <td>${close}</td>
      <td>${fmtMoney(row.market_value)}</td>
      <td class="${gainLossClass(row.pnl)}">${fmtMoney(row.pnl)}</td>
      <td class="${gainLossClass(row.pnl)}">${fmtPct(row.pnl_pct)}</td>
      <td><button class="link-btn" data-delete="${row.id}">✕</button></td>
    `;
    tr.addEventListener("click", (event) => {
      if (event.target.dataset.delete) return;
      selectTicker(row.ticker);
    });
    tbody.appendChild(tr);
  }
  tbody.querySelectorAll("[data-delete]").forEach((btn) =>
    btn.addEventListener("click", async () => {
      try {
        await api(`/positions/${btn.dataset.delete}`, { method: "DELETE" });
        await loadPortfolio();
        toast("Position deleted");
      } catch (err) {
        toast(err.message, true);
      }
    })
  );
}

async function selectTicker(ticker) {
  state.selectedTicker = ticker;
  try {
    const series = await api(`/stocks/${ticker}/series`);
    renderChart(series);
  } catch (err) {
    toast(err.message, true);
  }
}

function renderChart(series) {
  $("chart-title").textContent =
    `${series.ticker} — price history & 30-day forecast (${series.currency})`;
  const historyLabels = series.history.map((p) => p.date);
  const forecastLabels = series.forecast.map((p) => p.date);
  const labels = [...historyLabels, ...forecastLabels];
  const historyData = series.history.map((p) => p.close);
  // pad forecast so it starts where history ends
  const forecastData = [
    ...Array(Math.max(historyLabels.length - 1, 0)).fill(null),
    historyData[historyData.length - 1],
    ...series.forecast.map((p) => p.predicted_close),
  ];
  if (state.chart) state.chart.destroy();
  state.chart = new Chart($("chart-canvas"), {
    type: "line",
    data: {
      labels,
      datasets: [
        {
          label: "Close",
          data: historyData,
          borderColor: "#2456a6",
          backgroundColor: "rgba(36,86,166,0.08)",
          pointRadius: 0,
          borderWidth: 2,
          fill: true,
        },
        {
          label: "Forecast",
          data: forecastData,
          borderColor: "#c77817",
          borderDash: [6, 4],
          pointRadius: 0,
          borderWidth: 2,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      scales: { x: { ticks: { maxTicksLimit: 12 } } },
    },
  });
}

// ---------- loading ----------

async function loadPortfolio() {
  try {
    state.portfolio = await api("/portfolio");
    renderTiles();
    renderPositions();
  } catch (err) {
    toast(err.message, true);
  }
}

// ---------- events ----------

$("currency-toggle").addEventListener("click", (event) => {
  const currency = event.target.dataset.currency;
  if (!currency || currency === state.currency) return;
  state.currency = currency;
  document
    .querySelectorAll("#currency-toggle button")
    .forEach((b) => b.classList.toggle("active", b.dataset.currency === currency));
  renderTiles();
  renderPositions();
});

$("add-ticker-btn").addEventListener("click", async () => {
  const input = $("ticker-input");
  const errEl = $("ticker-error");
  errEl.textContent = "";
  const ticker = input.value.trim();
  if (!ticker) return;
  const btn = $("add-ticker-btn");
  btn.disabled = true;
  try {
    const added = await api("/stocks", {
      method: "POST",
      body: JSON.stringify({ ticker }),
    });
    input.value = "";
    toast(`Added ${added.ticker} (${added.name})`);
    await loadPortfolio();
    selectTicker(added.ticker);
  } catch (err) {
    errEl.textContent = err.message;
  } finally {
    btn.disabled = false;
  }
});

$("add-position-btn").addEventListener("click", async () => {
  const errEl = $("position-error");
  errEl.textContent = "";
  const payload = {
    ticker: $("pos-ticker").value.trim(),
    shares: parseFloat($("pos-shares").value),
    cost_per_share: parseFloat($("pos-cost").value),
    cost_currency: $("pos-currency").value,
  };
  if (!payload.ticker || !(payload.shares > 0) || !(payload.cost_per_share > 0)) {
    errEl.textContent = "Enter a ticker, positive shares, and positive cost.";
    return;
  }
  try {
    await api("/positions", { method: "POST", body: JSON.stringify(payload) });
    ["pos-ticker", "pos-shares", "pos-cost"].forEach((id) => ($(id).value = ""));
    toast("Position added");
    await loadPortfolio();
  } catch (err) {
    errEl.textContent = err.message;
  }
});

$("refresh-btn").addEventListener("click", async () => {
  const btn = $("refresh-btn");
  btn.disabled = true;
  btn.textContent = "Refreshing…";
  try {
    const result = await api("/refresh", { method: "POST" });
    const failures = result.errors.length + (result.fx_error ? 1 : 0);
    if (failures > 0) {
      toast(`Refreshed with ${failures} error(s) — showing last saved data`, true);
    } else {
      toast(`Refreshed ${result.refreshed.length} stock(s), USD/HKD ${result.usdhkd.toFixed(4)}`);
    }
    await loadPortfolio();
    if (state.selectedTicker) selectTicker(state.selectedTicker);
  } catch (err) {
    toast(err.message, true);
  } finally {
    btn.disabled = false;
    btn.textContent = "Refresh";
  }
});

// ---------- init ----------

loadPortfolio();
```

- [ ] **Step 2: End-to-end smoke test**

1. Terminal A, from `backend/`: `uvicorn main:app --port 8000`
2. Terminal B, from `frontend/`: `node server.js`
3. Open `http://localhost:3000` in a browser.
4. Add ticker `AAPL` → toast appears, chart renders with solid history + dashed forecast.
5. Add a position (AAPL, 10 shares, cost 200, USD) → tiles and table populate.
6. Click the HKD/USD toggle → all figures switch instantly.
7. Click Refresh → "Refreshed 1 stock(s)…" toast; timestamp line updates.
8. Try adding ticker `ZZZZNOTREAL` → inline error appears next to the input.

Expected: all eight checks pass. (Requires internet for Yahoo Finance.)

- [ ] **Step 3: Commit**

```bash
git add frontend/public/app.js
git commit -m "feat: dashboard logic - tiles, positions, chart, refresh, currency toggle"
```

---

### Task 10: README and final verification

**Files:**
- Modify: `README.md`

**Interfaces:**
- Consumes: everything; documents how to run both servers.

- [ ] **Step 1: Write the README**

Replace `README.md` content with:

````markdown
# Stock Management Tool

A locally-run stock portfolio dashboard. Track tickers, record positions
(bought in HKD or USD), and see unrealized P&L, a live USD/HKD rate, and
per-stock price history with a 30-day forecast — all stored in a local
SQLite file (`backend/local.db`), with market data from Yahoo Finance.

## Run it

**Backend** (Python 3.11+, port 8000):

```bash
cd backend
pip install -r requirements.txt
uvicorn main:app --port 8000
```

**Frontend** (Node 18+, port 3000):

```bash
cd frontend
npm install
node server.js
```

Open http://localhost:3000.

## Usage

1. Add a ticker (e.g. `AAPL` or `0005.HK`) — the backend pulls 1 year of
   prices from Yahoo Finance and computes a 30-day linear forecast.
2. Add positions: shares plus your buy-in cost per share, in HKD or USD.
3. The tiles show market value, cost basis, and unrealized P&L; use the
   HKD/USD toggle to switch display currency (conversion uses the live
   USD/HKD rate from Yahoo).
4. Click a row in the positions table to plot that stock's history and
   forecast. Data refreshes only when you press **Refresh**.

## Tests

```bash
cd backend
python -m pytest -v
```

Tests are network-free (Yahoo calls are mocked).

## Notes

- Stocks trading in currencies other than HKD/USD are treated as USD.
- The forecast is a least-squares linear fit over the last 90 closes —
  a toy model, not investment advice.

## Design docs

- Spec: `docs/superpowers/specs/2026-07-06-stock-management-tool-design.md`
- Plan: `docs/superpowers/plans/2026-07-06-stock-management-tool.md`
````

- [ ] **Step 2: Run the full backend suite one last time**

Run from `backend/`: `python -m pytest -v`
Expected: all tests PASS.

- [ ] **Step 3: Commit**

```bash
git add README.md
git commit -m "docs: README with run and usage instructions"
```