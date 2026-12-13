"""Market-data adapters for OKX public SWAP endpoints and Yahoo Finance.

No private exchange endpoints or order execution are used in this module.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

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

# Daily and weekly UTC candles make multi-timeframe comparisons consistent.
TIMEFRAME_MAP = {
    "1m": ("1m", 60_000),
    "5m": ("5m", 300_000),
    "15m": ("15m", 900_000),
    "1h": ("1H", 3_600_000),
    "4h": ("4H", 14_400_000),
    "1d": ("1Dutc", 86_400_000),
    "1w": ("1Wutc", 604_800_000),
}

SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "TEWS-Monitor/1.0 (+read-only)"})
_RETRY = Retry(
    total=3,
    connect=3,
    read=3,
    backoff_factor=0.35,
    status_forcelist=(429, 500, 502, 503, 504),
    allowed_methods=frozenset({"GET"}),
    respect_retry_after_header=True,
)
SESSION.mount("https://", HTTPAdapter(max_retries=_RETRY))


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def okx_get(path: str, params: dict[str, Any]) -> list[dict[str, Any]] | list[list[str]]:
    """Call an OKX public endpoint and validate its envelope."""
    response = SESSION.get(f"{OKX_BASE}{path}", params=params, timeout=(5, 20))
    response.raise_for_status()
    try:
        payload = response.json()
    except ValueError as exc:
        raise RuntimeError("Respons OKX bukan JSON yang valid.") from exc

    if not isinstance(payload, dict) or str(payload.get("code")) != "0":
        code = payload.get("code", "unknown") if isinstance(payload, dict) else "unknown"
        message = payload.get("msg", "Respons tidak valid") if isinstance(payload, dict) else "Respons tidak valid"
        raise RuntimeError(f"OKX API error: {code} - {message}")

    data = payload.get("data", [])
    if not isinstance(data, list):
        raise RuntimeError("Format data OKX tidak sesuai.")
    return data


def _validate_ohlcv(df: pd.DataFrame, inst_id: str) -> None:
    numeric = ["open", "high", "low", "close", "volume"]
    if df.empty:
        raise ValueError(f"Tidak ada candle tertutup untuk {inst_id}.")
    if df[numeric].isna().any().any():
        raise ValueError(f"Ada nilai OHLCV kosong untuk {inst_id}.")
    if (df[["open", "high", "low", "close"]] <= 0).any().any() or (df["volume"] < 0).any():
        raise ValueError(f"Harga atau volume tidak valid untuk {inst_id}.")
    if (
        (df["high"] < df["low"]).any()
        or (df["high"] < df[["open", "close"]].max(axis=1)).any()
        or (df["low"] > df[["open", "close"]].min(axis=1)).any()
    ):
        raise ValueError(f"Struktur OHLC tidak valid untuk {inst_id}.")


def fetch_ohlcv(symbol: str, timeframe: str = "1h", limit: int = 250) -> pd.DataFrame:
    """Fetch completed candles only. `volume` is quote-currency volume."""
    inst_id = WATCHLIST.get(symbol, symbol)
    if timeframe not in TIMEFRAME_MAP:
        raise ValueError(f"Timeframe tidak didukung: {timeframe}")

    bar, duration_ms = TIMEFRAME_MAP[timeframe]
    safe_limit = min(max(int(limit), 60), 300)
    candles = okx_get(
        "/api/v5/market/candles",
        {"instId": inst_id, "bar": bar, "limit": str(safe_limit)},
    )
    if not candles:
        raise ValueError(f"OKX tidak mengembalikan candle untuk {inst_id} ({timeframe}).")

    rows: list[dict[str, Any]] = []
    for candle in candles:
        if not isinstance(candle, (list, tuple)) or len(candle) < 9:
            raise ValueError(f"Format candle OKX tidak sesuai untuk {inst_id}.")
        if str(candle[8]) != "1":
            continue
        try:
            open_time = pd.to_datetime(int(candle[0]), unit="ms", utc=True)
            rows.append({
                "timestamp": open_time,
                "candle_close_time": open_time + pd.Timedelta(milliseconds=duration_ms),
                "open": float(candle[1]),
                "high": float(candle[2]),
                "low": float(candle[3]),
                "close": float(candle[4]),
                "volume_contracts": float(candle[5]),
                "volume_base": float(candle[6]),
                "volume": float(candle[7]),  # volCcyQuote: USDT for USDT swaps
            })
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f"Nilai candle OKX tidak dapat dibaca untuk {inst_id}.") from exc

    if not rows:
        raise ValueError(f"Belum ada candle tertutup untuk {inst_id} ({timeframe}).")

    frame = (
        pd.DataFrame(rows)
        .sort_values("timestamp")
        .drop_duplicates(subset=["timestamp"])
        .reset_index(drop=True)
    )
    _validate_ohlcv(frame, inst_id)
    if len(frame) < min(60, safe_limit):
        raise ValueError(
            f"Candle tertutup {inst_id} ({timeframe}) hanya {len(frame)}; minimal 60 diperlukan."
        )
    return frame


def fetch_derivatives(symbol: str) -> dict[str, Any]:
    """Fetch latest funding and open-interest snapshots for one SWAP."""
    inst_id = WATCHLIST.get(symbol, symbol)
    funding_rate = None
    funding_time = None
    funding_warning = None
    oi_usd = None
    oi_time = None
    oi_warning = None

    try:
        funding_data = okx_get("/api/v5/public/funding-rate", {"instId": inst_id})
        if funding_data:
            funding_rate = float(funding_data[0]["fundingRate"])
            funding_time = funding_data[0].get("fundingTime") or funding_data[0].get("ts")
        else:
            funding_warning = "Funding Rate tidak tersedia dari OKX."
    except Exception as exc:
        funding_warning = f"Funding Rate: {str(exc)[:140]}"

    try:
        oi_data = okx_get(
            "/api/v5/public/open-interest",
            {"instType": "SWAP", "instId": inst_id},
        )
        if oi_data and oi_data[0].get("oiUsd") not in (None, ""):
            oi_usd = float(oi_data[0]["oiUsd"])
            oi_time = oi_data[0].get("ts")
        else:
            oi_warning = "Open Interest USD tidak tersedia dari OKX."
    except Exception as exc:
        oi_warning = f"Open Interest: {str(exc)[:140]}"

    warnings = [w for w in (funding_warning, oi_warning) if w]
    return {
        "funding_rate": funding_rate,
        "funding_timestamp": _parse_okx_timestamp(funding_time),
        "open_interest": oi_usd,
        "open_interest_timestamp": _parse_okx_timestamp(oi_time),
        "open_interest_unit": "USD",
        "provider": "OKX public SWAP API",
        "warnings": warnings,
    }


def _parse_okx_timestamp(value: Any) -> pd.Timestamp | None:
    if value in (None, ""):
        return None
    try:
        return pd.to_datetime(int(value), unit="ms", utc=True)
    except (TypeError, ValueError, OverflowError):
        return None


def fetch_crypto(symbol: str, timeframe: str = "1h", limit: int = 250):
    """Backward-compatible wrapper used by earlier TEWS versions."""
    frame = fetch_ohlcv(symbol, timeframe=timeframe, limit=limit)
    derivatives = fetch_derivatives(symbol)
    return frame, derivatives


def fetch_macro(period: str = "5d", interval: str = "1h") -> dict[str, dict[str, Any]]:
    """Fetch macro proxy snapshots. Yahoo Finance is delayed/not guaranteed real-time."""
    # Lazy import keeps core market analysis/tests usable if yfinance is unavailable.
    import yfinance as yf

    result: dict[str, dict[str, Any]] = {}
    for label, ticker in MACRO_TICKERS.items():
        try:
            raw = yf.download(
                ticker,
                period=period,
                interval=interval,
                progress=False,
                auto_adjust=False,
                threads=False,
                group_by="column",
            )
            if raw is None or raw.empty or "Close" not in raw.columns:
                result[label] = {"value": None, "timestamp": None, "ticker": ticker, "error": "Data tidak tersedia."}
                continue

            close = raw["Close"]
            if isinstance(close, pd.DataFrame):
                close = close.iloc[:, 0]
            valid = pd.to_numeric(close, errors="coerce").dropna()
            if valid.empty:
                result[label] = {"value": None, "timestamp": None, "ticker": ticker, "error": "Tidak ada harga valid."}
                continue

            ts = pd.Timestamp(valid.index[-1])
            # Intraday yfinance indexes are normally timezone-aware. Unknown-naive
            # timestamps are treated as UTC and explicitly flagged in the result.
            assumed_utc = ts.tzinfo is None
            ts = ts.tz_localize("UTC") if assumed_utc else ts.tz_convert("UTC")
            result[label] = {
                "value": float(valid.iloc[-1]),
                "timestamp": ts,
                "ticker": ticker,
                "timestamp_assumed_utc": assumed_utc,
            }
        except Exception as exc:
            result[label] = {
                "value": None,
                "timestamp": None,
                "ticker": ticker,
                "error": str(exc)[:180],
            }
    return result
