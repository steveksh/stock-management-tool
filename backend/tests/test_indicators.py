import indicators


def test_rsi_all_gains_is_100():
    closes = [float(i) for i in range(1, 31)]  # strictly rising
    result = indicators.rsi(closes)
    assert result[:14] == [None] * 14
    assert all(v == 100.0 for v in result[14:])


def test_rsi_bounded_0_100():
    closes = [100 + ((-1) ** i) * (i % 7) for i in range(60)]
    result = indicators.rsi(closes)
    assert all(0.0 <= v <= 100.0 for v in result if v is not None)


def test_rsi_too_few_points_all_none():
    assert indicators.rsi([1.0] * 10) == [None] * 10


def test_macd_constant_series_is_zero():
    result = indicators.macd([50.0] * 40)
    assert all(abs(v) < 1e-9 for v in result["macd"])
    assert all(abs(v) < 1e-9 for v in result["histogram"])


def test_macd_lengths_match_input():
    closes = [float(i) for i in range(50)]
    result = indicators.macd(closes)
    assert len(result["macd"]) == 50
    assert len(result["signal"]) == 50
    assert len(result["histogram"]) == 50


def test_macd_too_few_points():
    result = indicators.macd([1.0])
    assert result == {"macd": [None], "signal": [None], "histogram": [None]}
