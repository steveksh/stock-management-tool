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
