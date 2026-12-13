import pandas as pd

from tews.analysis import add_indicators, assess_market
from tests.helpers import candles


def test_add_indicators_and_assessment_are_valid():
    frame = candles(260, timeframe="1h", age_hours=0.5)
    output = add_indicators(frame)
    assert {"ema20", "ema50", "rsi14", "atr_pct", "volume_ratio"}.issubset(output.columns)
    result = assess_market(frame, {"funding_rate": 0.0001, "open_interest": 10_000}, 90)
    assert result["status"] == "OK"
    assert result["bias"] in {"PANTAU BULLISH", "PANTAU BEARISH", "NETRAL / TUNGGU"}


def test_stale_h1_data_is_blocked():
    frame = candles(260, timeframe="1h", age_hours=3)
    result = assess_market(frame, {}, max_age_minutes=90)
    assert result["status"] == "DATA_KEDALUWARSA"


def test_invalid_ohlc_is_rejected():
    frame = candles(260, timeframe="1h")
    frame.loc[frame.index[-1], "high"] = frame.loc[frame.index[-1], "open"] - 1
    result = assess_market(frame, {})
    assert result["status"] == "DATA_TIDAK_VALID"
