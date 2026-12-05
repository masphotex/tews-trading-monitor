
from __future__ import annotations
import numpy as np
import pandas as pd


def add_indicators(df: pd.DataFrame) -> pd.DataFrame:
    x = df.copy()
    c, h, l = x.close, x.high, x.low
    x["ema20"] = c.ewm(span=20, adjust=False).mean()
    x["ema50"] = c.ewm(span=50, adjust=False).mean()
    delta = c.diff()
    gain = delta.clip(lower=0).ewm(alpha=1/14, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1/14, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    x["rsi14"] = 100 - (100 / (1 + rs))
    prev_close = c.shift(1)
    tr = pd.concat([(h-l), (h-prev_close).abs(), (l-prev_close).abs()], axis=1).max(axis=1)
    x["atr14"] = tr.ewm(alpha=1/14, adjust=False).mean()
    x["atr_pct"] = x.atr14 / c * 100
    x["volume_sma20"] = x.volume.rolling(20).mean()
    x["volume_ratio"] = x.volume / x.volume_sma20.replace(0, np.nan)
    x["return_1h_pct"] = c.pct_change() * 100
    return x


def assess_market(df: pd.DataFrame, derivatives: dict, max_age_minutes=90):
    if df is None or len(df) < 60:
        return {
            "status": "DATA UNAVAILABLE",
            "reason": "Data candle kurang dari 60",
            "score": None
        }

    x = add_indicators(df).dropna(
        subset=["ema20", "ema50", "rsi14", "atr_pct"]
    )

    if x.empty:
        return {
            "status": "DATA UNAVAILABLE",
            "reason": "Indikator gagal dihitung",
            "score": None
        }

    last = x.iloc[-1]
    age = (
        pd.Timestamp.now(tz="UTC") - last.timestamp
    ).total_seconds() / 60

    if age > max_age_minutes:
        return {
            "status": "STALE DATA",
            "reason": f"Candle terakhir berusia {age:.0f} menit",
            "score": None,
            "age_min": age
        }

    score = 0
    reasons = []

    if last.close > last.ema20 > last.ema50:
        score += 2
        reasons.append("Harga di atas EMA20 dan EMA50: struktur bullish")
    elif last.close < last.ema20 < last.ema50:
        score -= 2
        reasons.append("Harga di bawah EMA20 dan EMA50: struktur bearish")
    else:
        reasons.append("Struktur EMA belum searah")

    if last.rsi14 >= 60:
        score += 1
        reasons.append("Momentum RSI positif")
    elif last.rsi14 <= 40:
        score -= 1
        reasons.append("Momentum RSI negatif")
    else:
        reasons.append("RSI netral")

    if pd.notna(last.volume_ratio) and last.volume_ratio >= 1.5:
        reasons.append("Peningkatan volume terdeteksi")

    fr = derivatives.get("funding_rate")

    if fr is not None:
        if fr > 0.0005:
            reasons.append("Funding positif tinggi: risiko posisi long terlalu padat")
        elif fr < -0.0005:
            reasons.append("Funding negatif tinggi: risiko posisi short terlalu padat")

    vol = float(last.atr_pct)

    risk = (
        "TINGGI" if vol >= 2.0
        else "MENINGKAT" if vol >= 1.0
        else "NORMAL"
    )

    if abs(float(last.return_1h_pct or 0)) >= 2.5:
        risk = "TINGGI"
        reasons.append("Pergerakan candle 1 jam besar: peringatan volatilitas")

    bias = (
        "PANTAU BULLISH" if score >= 2
        else "PANTAU BEARISH" if score <= -2
        else "NETRAL / TUNGGU"
    )

    return {
        "status": "OK",
        "bias": bias,
        "risk": risk,
        "score": score,
        "price": float(last.close),
        "rsi14": float(last.rsi14),
        "atr_pct": vol,
        "volume_ratio": (
            None if pd.isna(last.volume_ratio)
            else float(last.volume_ratio)
        ),
        "funding_rate": fr,
        "open_interest": derivatives.get("open_interest"),
        "last_candle": last.timestamp,
        "age_min": age,
        "reasons": reasons,
        "indicators": x,
    }
