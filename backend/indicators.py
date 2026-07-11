"""MACD and RSI computed from daily closes. Outputs align 1:1 with the
input list; positions with not-yet-computable values hold None."""


def ema(values, period):
    # seeded with the first value (simplification; converges within ~2*period)
    k = 2 / (period + 1)
    out = []
    avg = None
    for v in values:
        avg = v if avg is None else v * k + avg * (1 - k)
        out.append(avg)
    return out


def macd(closes, fast=12, slow=26, signal=9):
    if len(closes) < 2:
        empty = [None] * len(closes)
        return {"macd": empty, "signal": list(empty), "histogram": list(empty)}
    ema_fast = ema(closes, fast)
    ema_slow = ema(closes, slow)
    macd_line = [f - s for f, s in zip(ema_fast, ema_slow)]
    signal_line = ema(macd_line, signal)
    histogram = [m - s for m, s in zip(macd_line, signal_line)]
    return {"macd": macd_line, "signal": signal_line, "histogram": histogram}


def rsi(closes, period=14):
    out = [None] * len(closes)
    if len(closes) < period + 1:
        return out
    gains = losses = 0.0
    for i in range(1, period + 1):
        delta = closes[i] - closes[i - 1]
        gains += max(delta, 0.0)
        losses += max(-delta, 0.0)
    avg_gain = gains / period
    avg_loss = losses / period

    def value(gain, loss):
        if loss == 0:
            return 100.0
        return 100.0 - 100.0 / (1.0 + gain / loss)

    out[period] = value(avg_gain, avg_loss)
    for i in range(period + 1, len(closes)):
        delta = closes[i] - closes[i - 1]
        # Wilder's smoothing
        avg_gain = (avg_gain * (period - 1) + max(delta, 0.0)) / period
        avg_loss = (avg_loss * (period - 1) + max(-delta, 0.0)) / period
        out[i] = value(avg_gain, avg_loss)
    return out
