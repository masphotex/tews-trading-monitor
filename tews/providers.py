from __future__ import annotations
import os, time
from datetime import datetime, timezone
import ccxt
import pandas as pd
import yfinance as yf

WATCHLIST = {
    "BTC/USDT": "BTC/USDT:USDT",
    "ETH/USDT": "ETH/USDT:USDT",
    "SOL/USDT": "SOL/USDT:USDT",
    "BNB/USDT": "BNB/USDT:USDT",
}
MACRO_TICKERS = {
    "Gold futures (GC=F)": "GC=F",
    "EUR/USD": "EURUSD=X",
    "DXY proxy": "DX-Y.NYB",
    "VIX": "^VIX",
    "WTI crude": "CL=F",
}


def utc_now():
    return datetime.now(timezone.utc)


def binance_client():
    # Public endpoints only. No credentials and no trading methods are used.
    return ccxt.binanceusdm({"enableRateLimit": True, "options": {"defaultType": "future"}})


def fetch_crypto(symbol: str, timeframe: str = "1h", limit: int = 250):
    ex = binance_client()
    market_symbol = WATCHLIST.get(symbol, symbol)
    ohlcv = ex.fetch_ohlcv(market_symbol, timeframe=timeframe, limit=limit)
    df = pd.DataFrame(ohlcv, columns=["timestamp", "open", "high", "low", "close", "volume"])
    if df.empty:
        raise ValueError(f"No OHLCV returned for {symbol}")
    df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
    # Derivatives metrics are best-effort; their absence must not be disguised.
    funding = None
    oi = None
    try:
        fr = ex.fetch_funding_rate(market_symbol)
        funding = fr.get("fundingRate")
    except Exception:
        pass
    try:
        oi_data = ex.fetch_open_interest(market_symbol)
        oi = oi_data.get("openInterestAmount") or oi_data.get("openInterestValue")
    except Exception:
        pass
    return df, {"funding_rate": funding, "open_interest": oi, "provider": "Binance USD-M public API"}


def fetch_macro(period="5d", interval="1h"):
    result = {}
    for label, ticker in MACRO_TICKERS.items():
        try:
            raw = yf.download(ticker, period=period, interval=interval, progress=False, auto_adjust=False, threads=False)
            if raw is None or raw.empty:
                result[label] = {"value": None, "timestamp": None, "error": "No data returned"}
                continue
            close = raw["Close"]
            if isinstance(close, pd.DataFrame):
                close = close.iloc[:, 0]
            valid = close.dropna()
            if valid.empty:
                result[label] = {"value": None, "timestamp": None, "error": "No valid close"}
                continue
            idx = valid.index[-1]
            ts = pd.Timestamp(idx)
            if ts.tzinfo is None:
                ts = ts.tz_localize("UTC")
            else:
                ts = ts.tz_convert("UTC")
            result[label] = {"value": float(valid.iloc[-1]), "timestamp": ts.to_pydatetime(), "ticker": ticker}
        except Exception as exc:
            result[label] = {"value": None, "timestamp": None, "error": str(exc)[:180]}
    return result
