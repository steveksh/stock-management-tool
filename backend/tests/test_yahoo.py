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
