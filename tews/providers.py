
from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd
import requests
import yfinance as yf

OKX_BASE = "https://www.okx.com"

WATCHLIST = {
    "BTC/USDT": "BTC-USDT-SWAP",
    "ETH/USDT": "ETH-USDT-SWAP",
    "SOL/USDT": "SOL-USDT-SWAP",
    "BNB/USDT": "BNB-USDT-SWAP",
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


def okx_get(path: str, params: dict):
    url = f"{OKX_BASE}{path}"

    response = requests.get(
        url,
        params=params,
        timeout=20,
        headers={"User-Agent": "TEWS-Monitor/1.0"},
    )
    response.raise_for_status()

    data = response.json()

    if str(data.get("code")) != "0":
        raise RuntimeError(
            f"OKX API error: {data.get('code')} - {data.get('msg')}"
        )

    return data.get("data", [])


def fetch_crypto(symbol: str, timeframe: str = "1h", limit: int = 250):
    inst_id = WATCHLIST.get(symbol, symbol)

    # OKX candle interval
    bar_map = {
        "1m": "1m",
        "5m": "5m",
        "15m": "15m",
        "1h": "1H",
        "4h": "4H",
        "1d": "1D",
    }
    bar = bar_map.get(timeframe, "1H")

    # Historical candles
    candles = okx_get(
        "/api/v5/market/history-candles",
        {
            "instId": inst_id,
            "bar": bar,
            "limit": str(min(limit, 300)),
        },
    )

    if not candles:
        raise ValueError(f"OKX returned no candles for {inst_id}")

    rows = []

    for candle in candles:
        rows.append({
            "timestamp": int(candle[0]),
            "open": float(candle[1]),
            "high": float(candle[2]),
            "low": float(candle[3]),
            "close": float(candle[4]),
            "volume": float(candle[5]),
        })

    df = pd.DataFrame(rows)

    df["timestamp"] = pd.to_datetime(
        df["timestamp"], unit="ms", utc=True
    )

    # OKX returns newest candles first.
    df = df.sort_values("timestamp").reset_index(drop=True)

    # Funding rate
    funding = None
    try:
        funding_data = okx_get(
            "/api/v5/public/funding-rate",
            {"instId": inst_id},
        )
        if funding_data:
            funding = float(funding_data[0]["fundingRate"])
    except Exception:
        pass

    # Open Interest
    oi = None
    try:
        oi_data = okx_get(
            "/api/v5/public/open-interest",
            {
                "instType": "SWAP",
                "instId": inst_id,
            },
        )
        if oi_data:
            item = oi_data[0]
            oi_value = item.get("oiUsd") or item.get("oi")
            if oi_value is not None:
                oi = float(oi_value)
    except Exception:
        pass

    derivatives = {
        "funding_rate": funding,
        "open_interest": oi,
        "provider": "OKX public SWAP API",
    }

    return df, derivatives


def fetch_macro(period="5d", interval="1h"):
    result = {}

    for label, ticker in MACRO_TICKERS.items():
        try:
            raw = yf.download(
                ticker,
                period=period,
                interval=interval,
                progress=False,
                auto_adjust=False,
                threads=False,
            )

            if raw is None or raw.empty:
                result[label] = {
                    "value": None,
                    "timestamp": None,
                    "error": "No data returned",
                }
                continue

            close = raw["Close"]

            if isinstance(close, pd.DataFrame):
                close = close.iloc[:, 0]

            valid = close.dropna()

            if valid.empty:
                result[label] = {
                    "value": None,
                    "timestamp": None,
                    "error": "No valid close",
                }
                continue

            idx = valid.index[-1]
            ts = pd.Timestamp(idx)

            if ts.tzinfo is None:
                ts = ts.tz_localize("UTC")
            else:
                ts = ts.tz_convert("UTC")

            result[label] = {
                "value": float(valid.iloc[-1]),
                "timestamp": ts.to_pydatetime(),
                "ticker": ticker,
            }

        except Exception as exc:
            result[label] = {
                "value": None,
                "timestamp": None,
                "error": str(exc)[:180],
            }

    return result
