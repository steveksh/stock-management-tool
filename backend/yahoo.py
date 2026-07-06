import yfinance as yf


class TickerNotFound(Exception):
    pass


class YahooError(Exception):
    pass


def fetch_stock(ticker):
    t = yf.Ticker(ticker)
    try:
        hist = t.history(period="1y", interval="1d")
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
