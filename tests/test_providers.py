import pandas as pd
import pytest

from tews import providers


def fake_candles():
    now_ms = int(pd.Timestamp.now(tz="UTC").timestamp() * 1000)
    rows = []
    for i in range(75, 0, -1):
        ts = now_ms - i * 3_600_000
        rows.append([str(ts), "100", "102", "99", "101", "5", "5", "505", "1"])
    # An in-progress candle should be discarded.
    rows.insert(0, [str(now_ms), "101", "103", "100", "102", "2", "2", "204", "0"])
    return rows


def test_fetch_ohlcv_uses_quote_volume_and_drops_open_candle(monkeypatch):
    monkeypatch.setattr(providers, "okx_get", lambda path, params: fake_candles())
    frame = providers.fetch_ohlcv("BTC/USDT", "1h", 80)
    assert len(frame) == 75
    assert frame["volume"].iloc[-1] == 505
    assert frame["timestamp"].is_monotonic_increasing
    assert (frame["candle_close_time"] > frame["timestamp"]).all()


def test_invalid_timeframe_is_rejected():
    with pytest.raises(ValueError, match="Timeframe tidak didukung"):
        providers.fetch_ohlcv("BTC/USDT", "2w", 250)


def test_ohlc_structure_is_validated(monkeypatch):
    rows = fake_candles()
    rows[-1][2] = "99"  # high below open/close
    monkeypatch.setattr(providers, "okx_get", lambda path, params: rows)
    with pytest.raises(ValueError, match="Struktur OHLC"):
        providers.fetch_ohlcv("BTC/USDT", "1h", 80)
