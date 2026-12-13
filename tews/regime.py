"""Daily/weekly market-regime classification.

The labels are rule-based descriptions, not institutional cycle detection or a
backtested probability model. Sideways structures are kept distinct from
accumulation/distribution candidates because OHLCV alone cannot confirm them.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import numpy as np
import pandas as pd

REQUIRED = {"open", "high", "low", "close", "volume"}


@dataclass
class RegimeResult:
    status: str
    regime: str
    trend: str
    score: int | None
    risk: str
    age_hours: float | None
    reasons: list[str]
    indicators: dict[str, float | None]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _invalid(status: str, reason: str, age_hours: float | None = None) -> RegimeResult:
    return RegimeResult(status, "BELUM_DIKETAHUI", "UNKNOWN", None, "UNKNOWN", age_hours, [reason], {})


def add_regime_features(frame: pd.DataFrame) -> pd.DataFrame:
    required_columns = REQUIRED | {"timestamp", "candle_close_time"}
    missing = required_columns.difference(frame.columns)
    if missing:
        raise ValueError(f"Kolom regime tidak lengkap: {', '.join(sorted(missing))}")

    df = frame.copy()
    for column in REQUIRED:
        df[column] = pd.to_numeric(df[column], errors="coerce")
    df = df.dropna(subset=list(REQUIRED)).copy()
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True, errors="coerce")
    df["candle_close_time"] = pd.to_datetime(df["candle_close_time"], utc=True, errors="coerce")
    df = df.dropna(subset=["timestamp", "candle_close_time"]).sort_values("timestamp")
    price_columns = ["open", "high", "low", "close"]
    if (df[price_columns] <= 0).any().any() or (df["volume"] < 0).any():
        raise ValueError("Harga atau volume OHLCV tidak valid.")
    if (
        (df["high"] < df["low"]).any()
        or (df["high"] < df[["open", "close"]].max(axis=1)).any()
        or (df["low"] > df[["open", "close"]].min(axis=1)).any()
    ):
        raise ValueError("Struktur OHLC tidak valid.")

    close, high, low, volume = df.close, df.high, df.low, df.volume
    df["ema20"] = close.ewm(span=20, adjust=False, min_periods=20).mean()
    df["ema50"] = close.ewm(span=50, adjust=False, min_periods=50).mean()
    df["ema200"] = close.ewm(span=200, adjust=False, min_periods=200).mean()

    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    rs = gain / loss.replace(0, np.nan)
    rsi = 100 - (100 / (1 + rs))
    rsi = rsi.mask((loss == 0) & (gain > 0), 100)
    rsi = rsi.mask((gain == 0) & (loss > 0), 0)
    rsi = rsi.mask((gain == 0) & (loss == 0), 50)
    df["rsi14"] = rsi

    previous_close = close.shift(1)
    tr = pd.concat([(high - low), (high - previous_close).abs(), (low - previous_close).abs()], axis=1).max(axis=1)
    df["atr14"] = tr.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    df["atr_pct"] = df["atr14"] / close * 100
    df["volume_sma20"] = volume.rolling(20, min_periods=20).mean()
    df["volume_ratio"] = volume / df["volume_sma20"].replace(0, np.nan)
    df["return_pct"] = close.pct_change() * 100
    df["ema_spread_pct"] = (df["ema20"] - df["ema50"]) / close * 100
    df["ema200_distance_pct"] = (close - df["ema200"]) / df["ema200"] * 100
    df["rolling_high_20"] = high.rolling(20).max().shift(1)
    df["rolling_low_20"] = low.rolling(20).min().shift(1)
    df["breakout_up"] = close > df["rolling_high_20"]
    df["breakout_down"] = close < df["rolling_low_20"]
    return df


def classify_timeframe(
    frame: pd.DataFrame,
    timeframe: str,
    max_age_hours: float | None = None,
) -> RegimeResult:
    """Classify one closed-candle timeframe; stale/short data never gets a regime."""
    if timeframe not in {"1d", "1w"}:
        return _invalid("TIMEFRAME_TIDAK_VALID", "Regime hanya menerima timeframe 1D atau 1W.")
    if frame is None or len(frame) < 210:
        return _invalid("DATA_BELUM_CUKUP", "Minimal 210 candle tertutup dibutuhkan untuk EMA200.")

    try:
        df = add_regime_features(frame)
    except Exception as exc:
        return _invalid("DATA_TIDAK_VALID", str(exc)[:180])

    if len(df) < 210:
        return _invalid("DATA_BELUM_CUKUP", "Setelah validasi tersisa kurang dari 210 candle.")
    required_features = ["ema20", "ema50", "ema200", "rsi14", "atr_pct", "volume_ratio"]
    df = df.dropna(subset=required_features)
    if df.empty:
        return _invalid("DATA_TIDAK_VALID", "Indikator regime tidak dapat dihitung.")
    last = df.iloc[-1]

    age_hours = None
    if "candle_close_time" in df.columns:
        closed_at = pd.Timestamp(last["candle_close_time"])
        if pd.isna(closed_at):
            return _invalid("DATA_TIDAK_VALID", "Timestamp candle penutup tidak valid.")
        age_seconds = (pd.Timestamp.now(tz="UTC") - closed_at).total_seconds()
        if age_seconds < -120:
            return _invalid("WAKTU_DATA_TIDAK_VALID", "Waktu candle berada di masa depan.")
        age_hours = max(0.0, age_seconds / 3600)
        allowed_age = max_age_hours if max_age_hours is not None else (36 if timeframe == "1d" else 8 * 24)
        if age_hours > allowed_age:
            return _invalid("DATA_KEDALUWARSA", f"Candle {timeframe.upper()} terakhir ditutup {age_hours:.1f} jam lalu.", age_hours)

    price = float(last.close)
    ema20, ema50, ema200 = float(last.ema20), float(last.ema50), float(last.ema200)
    rsi, atr_pct = float(last.rsi14), float(last.atr_pct)
    volume_ratio = float(last.volume_ratio) if pd.notna(last.volume_ratio) else None
    breakout_up, breakout_down = bool(last.breakout_up), bool(last.breakout_down)

    bullish_structure = price > ema200 and ema20 > ema50
    bearish_structure = price < ema200 and ema20 < ema50
    improving_below_ema200 = price < ema200 and ema20 > ema50
    weakening_above_ema200 = price > ema200 and ema20 < ema50

    score = 0
    reasons: list[str] = []
    if price > ema200:
        score += 2
        reasons.append("Harga berada di atas EMA200.")
    else:
        score -= 2
        reasons.append("Harga berada di bawah EMA200.")
    if ema20 > ema50:
        score += 2
        reasons.append("EMA20 berada di atas EMA50.")
    else:
        score -= 2
        reasons.append("EMA20 berada di bawah EMA50.")
    if rsi >= 55:
        score += 1
        reasons.append("RSI menunjukkan momentum bullish.")
    elif rsi <= 45:
        score -= 1
        reasons.append("RSI menunjukkan momentum bearish.")
    else:
        reasons.append("RSI berada di area netral.")
    if breakout_up:
        score += 1
        reasons.append("Close menembus high 20 candle sebelumnya.")
    elif breakout_down:
        score -= 1
        reasons.append("Close menembus low 20 candle sebelumnya.")
    if volume_ratio is not None and volume_ratio >= 1.5:
        reasons.append("Volume minimal 1,5 kali rata-rata 20 candle.")

    # These labels are candidates based on price/EMA structure; they do not
    # claim to prove institutional accumulation or distribution.
    if bullish_structure and (rsi >= 55 or breakout_up):
        trend, regime = "BULLISH", "EXPANSION"
        reasons.append("Struktur bullish disertai momentum/breakout: fase ekspansi terindikasi.")
    elif bearish_structure and (rsi <= 45 or breakout_down):
        trend, regime = "BEARISH", "CONTRACTION"
        reasons.append("Struktur bearish disertai momentum/breakdown: fase kontraksi terindikasi.")
    elif improving_below_ema200:
        trend, regime = "ACCUMULATION_CANDIDATE", "ACCUMULATION_CANDIDATE"
        reasons.append("Momentum pendek membaik di bawah EMA200; kandidat akumulasi, belum terkonfirmasi.")
    elif weakening_above_ema200:
        trend, regime = "DISTRIBUTION_CANDIDATE", "DISTRIBUTION_CANDIDATE"
        reasons.append("Momentum pendek melemah di atas EMA200; kandidat distribusi, belum terkonfirmasi.")
    elif bullish_structure:
        trend, regime = "BULLISH", "BULLISH_TREND"
        reasons.append("Struktur bullish ada, tetapi ekspansi belum terkonfirmasi.")
    elif bearish_structure:
        trend, regime = "BEARISH", "BEARISH_TREND"
        reasons.append("Struktur bearish ada, tetapi kontraksi belum terkonfirmasi.")
    else:
        trend, regime = "SIDEWAYS", "RANGE / TRANSISI"
        reasons.append("Struktur belum membentuk arah yang jelas.")

    if timeframe == "1d":
        risk = "TINGGI" if atr_pct >= 7.0 or abs(float(last.return_pct)) >= 10.0 else "SEDANG" if atr_pct >= 4.0 else "RENDAH"
    else:
        risk = "TINGGI" if atr_pct >= 12.0 else "SEDANG" if atr_pct >= 7.0 else "RENDAH"

    values = {
        "close": price,
        "ema20": ema20,
        "ema50": ema50,
        "ema200": ema200,
        "rsi14": rsi,
        "atr_pct": atr_pct,
        "volume_ratio": volume_ratio,
        "ema200_distance_pct": float(last.ema200_distance_pct),
    }
    return RegimeResult("OK", regime, trend, score, risk, age_hours, reasons, values)


def combine_daily_weekly(
    daily: pd.DataFrame,
    weekly: pd.DataFrame,
    intraday_risk: str | None = None,
) -> dict[str, Any]:
    """Weekly sets the main direction; Daily is the setup timeframe; H1 risk gates it."""
    d = classify_timeframe(daily, "1d")
    w = classify_timeframe(weekly, "1w")
    invalid = [x for x in (d, w) if x.status != "OK"]
    if invalid:
        reason = "Daily dan Weekly wajib memiliki minimal 210 candle tertutup dan data yang masih segar."
        return {
            "status": "DATA_TIDAK_SIAP",
            "regime": w.regime,
            "bias": "BELUM_DIKETAHUI",
            "signal": "WAIT",
            "daily": d.to_dict(),
            "weekly": w.to_dict(),
            "reasons": [reason],
            "execution": "MANUAL_ONLY",
        }

    reasons: list[str] = []
    intraday_is_valid = intraday_risk in {"NORMAL", "MENINGKAT"}
    if w.trend == "BULLISH" and d.trend == "BULLISH":
        if d.risk == "TINGGI" or intraday_risk == "TINGGI":
            signal, bias = "WAIT", "BULLISH DENGAN RISIKO TINGGI"
            reasons.append("Arah Daily dan Weekly bullish, tetapi risiko Daily atau H1 tinggi.")
        elif not intraday_is_valid:
            signal, bias = "WAIT", "DATA H1 BELUM VALID"
            reasons.append("Setup diblokir karena risiko/status H1 tidak dapat divalidasi.")
        else:
            signal, bias = "BUY_SETUP", "BULLISH"
            reasons.append("Weekly dan Daily sama-sama bullish; setup BUY terpantau, bukan perintah entry.")
    elif w.trend == "BEARISH" and d.trend == "BEARISH":
        if d.risk == "TINGGI" or intraday_risk == "TINGGI":
            signal, bias = "WAIT", "BEARISH DENGAN RISIKO TINGGI"
            reasons.append("Arah Daily dan Weekly bearish, tetapi risiko Daily atau H1 tinggi.")
        elif not intraday_is_valid:
            signal, bias = "WAIT", "DATA H1 BELUM VALID"
            reasons.append("Setup diblokir karena risiko/status H1 tidak dapat divalidasi.")
        else:
            signal, bias = "SELL_SETUP", "BEARISH"
            reasons.append("Weekly dan Daily sama-sama bearish; setup SELL terpantau, bukan perintah entry.")
    else:
        signal, bias = "WAIT", "MIXED / BELUM SEARAH"
        reasons.append("Daily dan Weekly belum searah secara struktural.")

    return {
        "status": "OK",
        "regime": w.regime,
        "bias": bias,
        "signal": signal,
        "daily": d.to_dict(),
        "weekly": w.to_dict(),
        "reasons": reasons,
        "execution": "MANUAL_ONLY",
    }
