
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
    "Emas (Gold Futures)": "GC=F",
    "EUR/USD": "EURUSD=X",
    "Indeks Dolar AS (DXY)": "DX-Y.NYB",
    "Indeks Volatilitas (VIX)": "^VIX",
    "Minyak WTI": "CL=F",
}

TIMEFRAME_MAP = {
    "1m": ("1m", 60_000),
    "5m": ("5m", 300_000),
    "15m": ("15m", 900_000),
    "1h": ("1H", 3_600_000),
    "4h": ("4H", 14_400_000),
    "1d": ("1D", 86_400_000),
}

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": "TEWS-Monitor/1.0"
})


def utc_now():
    return datetime.now(timezone.utc)


def okx_get(path: str, params: dict):
    url = f"{OKX_BASE}{path}"

    response = SESSION.get(
        url,
        params=params,
        timeout=20,
    )
    response.raise_for_status()

    try:
        data = response.json()
    except ValueError as exc:
        raise RuntimeError(
            "Respons OKX bukan JSON yang valid."
        ) from exc

    if str(data.get("code")) != "0":
        raise RuntimeError(
            f"OKX API error: {data.get('code')} - {data.get('msg')}"
        )

    return data.get("data", [])


def fetch_crypto(
    symbol: str,
    timeframe: str = "1h",
    limit: int = 250,
):
    inst_id = WATCHLIST.get(symbol, symbol)

    if timeframe not in TIMEFRAME_MAP:
        raise ValueError(
            f"Timeframe tidak didukung: {timeframe}"
        )

    bar, duration_ms = TIMEFRAME_MAP[timeframe]

    # Ambil candle terbaru dari OKX.
    candles = okx_get(
        "/api/v5/market/candles",
        {
            "instId": inst_id,
            "bar": bar,
            "limit": str(min(max(int(limit), 60), 300)),
        },
    )

    if not candles:
        raise ValueError(
            f"OKX tidak mengembalikan candle untuk {inst_id}"
        )

    rows = []

    for candle in candles:
        if len(candle) < 9:
            raise ValueError(
                f"Format candle OKX tidak sesuai untuk {inst_id}"
            )

        # Jangan menggunakan candle yang belum selesai.
        if str(candle[8]) != "1":
            continue

        timestamp = pd.to_datetime(
            int(candle[0]),
            unit="ms",
            utc=True,
        )

        close_time = timestamp + pd.Timedelta(
            milliseconds=duration_ms
        )

        rows.append({
            "timestamp": timestamp,
            "candle_close_time": close_time,
            "open": float(candle[1]),
            "high": float(candle[2]),
            "low": float(candle[3]),
            "close": float(candle[4]),

            # Volume dalam mata uang kuotasi:
            # USDT untuk kontrak BTC-USDT-SWAP dan sejenisnya.
            "volume": float(candle[7]),

            # Simpan volume kontrak untuk pemeriksaan tambahan.
            "volume_contracts": float(candle[5]),
            "volume_base": float(candle[6]),
        })

    if not rows:
        raise ValueError(
            f"Belum ada candle tertutup untuk {inst_id}"
        )

    df = pd.DataFrame(rows)

    df = (
        df.sort_values("timestamp")
        .drop_duplicates(subset=["timestamp"])
        .reset_index(drop=True)
    )

    if len(df) < 60:
        raise ValueError(
            f"Candle tertutup untuk {inst_id} kurang dari 60"
        )

    numeric_columns = [
        "open", "high", "low", "close", "volume"
    ]

    if df[numeric_columns].isna().any().any():
        raise ValueError(
            f"Ada nilai OHLCV kosong untuk {inst_id}"
        )

    if (df["close"] <= 0).any() or (df["volume"] < 0).any():
        raise ValueError(
            f"Data harga atau volume tidak valid untuk {inst_id}"
        )

    if (
        (df["high"] < df["low"]).any()
        or (df["high"] < df["close"]).any()
        or (df["low"] > df["close"]).any()
    ):
        raise ValueError(
            f"Struktur OHLC tidak valid untuk {inst_id}"
        )

    # Funding Rate
    funding = None
    funding_warning = None

    try:
        funding_data = okx_get(
            "/api/v5/public/funding-rate",
            {"instId": inst_id},
        )

        if funding_data:
            funding = float(
                funding_data[0]["fundingRate"]
            )
        else:
            funding_warning = "Funding Rate tidak tersedia"

    except Exception as exc:
        funding_warning = str(exc)[:160]

    # Open Interest
    oi_usd = None
    oi_warning = None

    try:
        oi_data = okx_get(
            "/api/v5/public/open-interest",
            {
                "instType": "SWAP",
                "instId": inst_id,
            },
        )

        if oi_data and oi_data[0].get("oiUsd") is not None:
            oi_usd = float(oi_data[0]["oiUsd"])
        else:
            oi_warning = "Open Interest USD tidak tersedia"

    except Exception as exc:
        oi_warning = str(exc)[:160]

    derivatives = {
        "funding_rate": funding,
        "open_interest": oi_usd,
        "open_interest_unit": "USD",
        "provider": "OKX public SWAP API",
        "warnings": [
            warning
            for warning in [funding_warning, oi_warning]
            if warning
        ],
        "last_candle_time": df.iloc[-1]["timestamp"],
        "last_candle_close_time": df.iloc[-1]["candle_close_time"],
        "candle_age_minutes": max(
            0.0,
            (
                utc_now() - df.iloc[-1]["candle_close_time"]
            ).total_seconds() / 60,
        ),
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
                    "error": "Data tidak tersedia",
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
                    "error": "Tidak ada harga valid",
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
