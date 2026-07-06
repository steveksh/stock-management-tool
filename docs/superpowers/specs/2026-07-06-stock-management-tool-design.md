# Stock Management Tool — Design

**Date:** 2026-07-06
**Status:** Approved

## Purpose

A personal, locally-run stock portfolio dashboard. The user adds stock tickers,
records their position holdings (shares and buy-in cost in HKD or USD), and sees
overall unrealized profit/loss, per-position detail, and a price time series with
a simple forecast. All market data comes from Yahoo Finance; the USD/HKD exchange
rate is fetched live rather than hardcoded.

## Architecture

Two top-level folders:

- **`backend/`** — Python FastAPI application, run with `uvicorn`, listening on
  `http://localhost:8000`. Persists everything to a SQLite file `backend/local.db`
  (Python `sqlite3` stdlib). Uses the `yfinance` package for stock prices and the
  USD/HKD rate. CORS is enabled so the browser can call it from the frontend origin.
- **`frontend/`** — A Node.js Express server (`node server.js`, port 3000) serving a
  single-page dashboard: plain HTML/CSS/vanilla JS, with Chart.js for the plot
  (installed via npm and served locally, no CDN). The browser calls the FastAPI
  backend directly at `localhost:8000`.

No background jobs: data updates only when a ticker is added or the user presses
the Refresh button (manual refresh model, chosen by the user).

## Database schema (`local.db`)

| Table | Columns |
|---|---|
| `stocks` | `ticker` (PK), `name`, `currency`, `added_at` |
| `prices` | `ticker`, `date`, `close` — PK (`ticker`, `date`) |
| `predictions` | `ticker`, `date`, `predicted_close`, `created_at` — PK (`ticker`, `date`) |
| `positions` | `id` (PK autoincrement), `ticker`, `shares`, `cost_per_share`, `cost_currency` (`HKD` or `USD`), `created_at` |
| `fx_rates` | `pair` (PK, e.g. `USDHKD`), `rate`, `fetched_at` |

`stocks.currency` is the currency the stock trades in, as reported by Yahoo
(e.g. HKD for `0005.HK`, USD for `AAPL`).

## Forecast model

Linear regression (least squares) over the last 90 daily closes, extrapolated
30 calendar days forward. Recomputed whenever prices are (re)fetched. Stored in
`predictions`, replacing previous rows for that ticker.

## API endpoints

- `POST /stocks` `{"ticker": "AAPL"}` — validate the ticker against Yahoo Finance;
  fetch 1 year of daily closes; compute and save the 30-day forecast; store stock
  metadata. Returns 404-style error with a clear message for unknown tickers.
- `GET /stocks` — list tracked stocks with latest close and last-updated timestamp.
- `DELETE /stocks/{ticker}` — remove the stock, its prices, predictions, and positions.
- `GET /stocks/{ticker}/series` — historical closes plus forecast points, shaped for
  the chart.
- `POST /positions` `{"ticker", "shares", "cost_per_share", "cost_currency"}` — record
  a holding. Ticker must already be tracked. `GET /positions` and
  `DELETE /positions/{id}` complete the set.
- `GET /portfolio` — dashboard summary: total market value, total cost basis, and
  unrealized P&L (absolute and %), each expressed in **both HKD and USD** using the
  latest stored FX rate, plus per-position rows with the same dual-currency figures.
  Includes the `fetched_at` of the FX rate and last price refresh so the UI can show
  staleness.
- `POST /refresh` — re-fetch latest prices for all tracked tickers, recompute
  forecasts, and fetch the live USD/HKD rate from Yahoo (`USDHKD=X`), storing it in
  `fx_rates`.

## Frontend UI

Single dashboard page:

1. **Summary tiles** — market value, cost basis, unrealized P&L (amount and %), with
   an **HKD/USD toggle** that switches all displayed figures instantly (both values
   already come from `GET /portfolio`).
2. **Add ticker** — text input + button, calls `POST /stocks`.
3. **Positions table** — one row per position with shares, cost, current value, and
   per-position P&L in the selected currency; a small form to add positions
   (ticker, shares, cost per share, HKD/USD) and delete buttons.
4. **Time series chart** — Chart.js line chart; clicking a ticker in the table loads
   `GET /stocks/{ticker}/series` showing history as a solid line and the 30-day
   forecast as a dashed extension.
5. **Refresh button** — calls `POST /refresh`, then reloads the dashboard. A
   "last refreshed" timestamp is always visible.

## Error handling

- Unknown/invalid ticker: API returns an error with a human-readable message; the UI
  shows it inline next to the add-ticker input.
- Yahoo Finance unreachable during refresh: API returns an error; the UI shows an
  error toast and keeps displaying the last saved data with its stale timestamp.
- Positions referencing a ticker that isn't tracked are rejected at the API level.

## Testing

- **Backend:** pytest suite with `yfinance` mocked (no network in tests): schema
  creation, add-stock flow, forecast math, portfolio currency conversion, refresh
  behavior, and error paths.
- **Frontend:** verified by running against the real backend (manual smoke test);
  no JS unit-test framework for this scope.

## Decisions log

- Frontend stack: plain Node + vanilla JS (user choice; no build step).
- "Revenue" = unrealized P&L (user confirmed).
- "Predictions" = simple local forecast model (user choice: linear trend).
- Display currency: HKD/USD toggle (user choice).
- Chart: per-stock price + forecast (user choice).
- Refresh: manual only, no auto-refresh or scheduler (user choice).