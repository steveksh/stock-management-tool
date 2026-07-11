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
                "broker": pos.get("broker", ""),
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

    # manually entered funds: broker deposits and liquid cash -> real profit
    funds = {}
    invested = _zero()
    liquid = _zero()
    for key, row in store.get_funds(conn).items():
        both = to_both(row["amount"], row["currency"], usdhkd)
        funds[key] = {"amount": row["amount"], "currency": row["currency"], "both": both}
        if key.startswith("investment"):
            invested = _add(invested, both)
        else:
            # liquid_funds, ib_value, ...: holdings that count toward liquidity
            liquid = _add(liquid, both)
    liquidity = _add(total_value, liquid)
    real_pnl = _sub(liquidity, invested)

    return {
        "totals": {
            "market_value": total_value,
            "cost_basis": total_cost,
            "pnl": total_pnl,
            "pnl_pct": _pct(total_pnl, total_cost),
            "invested": invested,
            "liquid_funds": liquid,
            "liquidity": liquidity,
            "real_pnl": real_pnl,
            "real_pnl_pct": _pct(real_pnl, invested),
        },
        "positions": rows,
        "funds": funds,
    }
