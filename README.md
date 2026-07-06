# Stock Management Tool

A locally-run stock portfolio dashboard. Track tickers, record positions
(bought in HKD or USD), and see unrealized P&L, a live USD/HKD rate, and
per-stock price history with a 30-day forecast — all stored in a local
SQLite file (`backend/local.db`), with market data from Yahoo Finance.

## Run it

**Backend** (Python 3.10+, port 8000):

```bash
cd backend
pip install -r requirements.txt
uvicorn main:app --port 8000
```

**Frontend** (Node 18+, port 8080):

```bash
cd frontend
npm install
node server.js
```

Open http://localhost:8080.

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
