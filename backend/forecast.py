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
