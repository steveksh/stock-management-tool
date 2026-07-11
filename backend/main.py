from typing import Literal

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

import db
import forecast
import indicators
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
    history = store.get_history(conn, ticker)
    closes = [h["close"] for h in history]
    return {
        "ticker": ticker,
        "currency": row["currency"],
        "history": history,
        "forecast": store.get_predictions(conn, ticker),
        "indicators": {
            "rsi": indicators.rsi(closes),
            "macd": indicators.macd(closes),
        },
    }


class AddPositionRequest(BaseModel):
    ticker: str = Field(min_length=1)
    shares: float = Field(gt=0)
    cost_per_share: float = Field(gt=0)
    cost_currency: Literal["HKD", "USD"]
    broker: Literal["IB", "HS", ""] = ""


@app.post("/positions", status_code=201)
def add_position(body: AddPositionRequest, conn=Depends(get_db)):
    ticker = body.ticker.strip().upper()
    if not store.stock_exists(conn, ticker):
        raise HTTPException(404, detail=f"'{ticker}' is not tracked; add the stock first")
    pos_id = store.add_position(
        conn, ticker, body.shares, body.cost_per_share, body.cost_currency, body.broker
    )
    return {
        "id": pos_id,
        "ticker": ticker,
        "shares": body.shares,
        "cost_per_share": body.cost_per_share,
        "cost_currency": body.cost_currency,
        "broker": body.broker,
    }


@app.get("/positions")
def list_positions(conn=Depends(get_db)):
    return {"positions": store.list_positions(conn)}


@app.delete("/positions/{position_id}")
def delete_position(position_id: int, conn=Depends(get_db)):
    if not store.delete_position(conn, position_id):
        raise HTTPException(404, detail=f"No position with id {position_id}")
    return {"deleted": position_id}


class FundRequest(BaseModel):
    key: Literal["investment_ib", "investment_hs", "liquid_funds", "ib_value"]
    amount: float = Field(ge=0)
    currency: Literal["HKD", "USD"]


@app.post("/funds")
def save_fund(body: FundRequest, conn=Depends(get_db)):
    store.save_fund(conn, body.key, body.amount, body.currency)
    return {"key": body.key, "amount": body.amount, "currency": body.currency}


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
