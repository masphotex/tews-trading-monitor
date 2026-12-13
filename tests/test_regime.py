from tews.regime import classify_timeframe, combine_daily_weekly
from tests.helpers import candles


def test_less_than_210_weekly_candles_blocks_regime():
    frame = candles(100, timeframe="1w")
    result = classify_timeframe(frame, "1w")
    assert result.status == "DATA_BELUM_CUKUP"
    assert result.trend == "UNKNOWN"


def test_daily_weekly_alignment_creates_watch_setup_only():
    daily = candles(260, direction=1, timeframe="1d", age_hours=3)
    weekly = candles(260, direction=1, timeframe="1w", age_hours=24)
    result = combine_daily_weekly(daily, weekly, intraday_risk="NORMAL")
    assert result["status"] == "OK"
    assert result["signal"] == "BUY_SETUP"
    assert result["execution"] == "MANUAL_ONLY"


def test_missing_h1_validation_blocks_setup():
    daily = candles(260, direction=1, timeframe="1d", age_hours=3)
    weekly = candles(260, direction=1, timeframe="1w", age_hours=24)
    result = combine_daily_weekly(daily, weekly, intraday_risk="UNKNOWN")
    assert result["signal"] == "WAIT"


def test_stale_weekly_data_blocks_setup():
    daily = candles(260, direction=1, timeframe="1d", age_hours=3)
    weekly = candles(260, direction=1, timeframe="1w", age_hours=240)
    result = combine_daily_weekly(daily, weekly, intraday_risk="NORMAL")
    assert result["signal"] == "WAIT"
    assert result["status"] == "DATA_TIDAK_SIAP"


def test_bearish_daily_weekly_alignment_creates_sell_setup():
    daily = candles(260, direction=-1, timeframe="1d", age_hours=3)
    weekly = candles(260, direction=-1, timeframe="1w", age_hours=24)
    result = combine_daily_weekly(daily, weekly, intraday_risk="NORMAL")
    assert result["signal"] == "SELL_SETUP"


def test_missing_close_timestamp_blocks_regime():
    frame = candles(260, timeframe="1d").drop(columns=["candle_close_time"])
    result = classify_timeframe(frame, "1d")
    assert result.status == "DATA_TIDAK_VALID"


def test_invalid_ohlc_structure_is_rejected():
    frame = candles(260, timeframe="1d")
    frame.loc[frame.index[-1], "high"] = frame.loc[frame.index[-1], "open"] - 1
    result = classify_timeframe(frame, "1d")
    assert result.status == "DATA_TIDAK_VALID"
