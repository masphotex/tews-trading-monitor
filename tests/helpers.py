from __future__ import annotations

import numpy as np
import pandas as pd


def candles(n=260, direction=1, timeframe="1d", age_hours=1):
    now = pd.Timestamp.now(tz="UTC")
    step = pd.Timedelta(days=1 if timeframe == "1d" else 7 if timeframe == "1w" else 1 / 24)
    close_time = now - pd.Timedelta(hours=age_hours)
    times = pd.date_range(end=close_time - step, periods=n, freq=step)
    values = 1000 + np.arange(n) * 0.35 * direction
    close = pd.Series(values, index=times)
    frame = pd.DataFrame({
        "timestamp": times,
        "candle_close_time": times + step,
        "open": close.shift(1).fillna(close.iloc[0]),
        "high": close + 1.0,
        "low": close - 1.0,
        "close": close,
        "volume": 1000.0 + (np.arange(n) % 7) * 20,
    })
    # Force a deterministic, valid, closed final timestamp for freshness tests.
    frame.loc[frame.index[-1], "candle_close_time"] = close_time
    return frame.reset_index(drop=True)
