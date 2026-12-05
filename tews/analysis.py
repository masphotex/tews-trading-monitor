
from __future__ import annotations

import numpy as np
import pandas as pd


def add_indicators(df: pd.DataFrame) -> pd.DataFrame:
    required = {
        "timestamp", "candle_close_time",
        "open", "high", "low", "close", "volume",
    }

    missing = required.difference(df.columns)
    if missing:
        raise ValueError(
            "Kolom data tidak tersedia: " + ", ".join(sorted(missing))
        )

    x = df.copy()

    for col in ["open", "high", "low", "close", "volume"]:
        x[col] = pd.to_numeric(x[col], errors="coerce")

    x["timestamp"] = pd.to_datetime(
        x["timestamp"], utc=True, errors="coerce"
    )
    x["candle_close_time"] = pd.to_datetime(
        x["candle_close_time"], utc=True, errors="coerce"
    )

    x = (
        x.dropna(subset=[
            "timestamp", "candle_close_time",
            "open", "high", "low", "close", "volume",
        ])
        .sort_values("timestamp")
        .drop_duplicates(subset=["timestamp"])
        .reset_index(drop=True)
    )

    if x.empty:
        raise ValueError("Tidak ada data candle valid.")

    if (
        (x["close"] <= 0).any()
        or (x["volume"] < 0).any()
        or (x["high"] < x["low"]).any()
    ):
        raise ValueError("Ditemukan harga atau volume yang tidak valid.")

    c = x["close"]
    h = x["high"]
    l = x["low"]

    # Exponential Moving Average
    x["ema20"] = c.ewm(span=20, adjust=False).mean()
    x["ema50"] = c.ewm(span=50, adjust=False).mean()

    # Relative Strength Index (Wilder smoothing)
    delta = c.diff()

    gain = delta.clip(lower=0).ewm(
        alpha=1 / 14, adjust=False
    ).mean()

    loss = (-delta.clip(upper=0)).ewm(
        alpha=1 / 14, adjust=False
    ).mean()

    rs = gain / loss.replace(0, np.nan)
    rsi = 100 - (100 / (1 + rs))

    rsi = rsi.mask((loss == 0) & (gain > 0), 100)
    rsi = rsi.mask((gain == 0) & (loss > 0), 0)
    rsi = rsi.mask((gain == 0) & (loss == 0), 50)

    x["rsi14"] = rsi

    # Average True Range (Wilder smoothing)
    prev_close = c.shift(1)

    tr = pd.concat(
        [
            h - l,
            (h - prev_close).abs(),
            (l - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)

    x["atr14"] = tr.ewm(
        alpha=1 / 14, adjust=False
    ).mean()

    x["atr_pct"] = x["atr14"] / c * 100

    # Volume ratio: volume kuotasi dalam USDT
    x["volume_sma20"] = x["volume"].rolling(20).mean()

    x["volume_ratio"] = (
        x["volume"] / x["volume_sma20"].replace(0, np.nan)
    )

    x["return_1h_pct"] = c.pct_change() * 100

    return x


def assess_market(
    df: pd.DataFrame,
    derivatives: dict,
    max_age_minutes: int = 90,
):
    if df is None or len(df) < 60:
        return {
            "status": "DATA_TIDAK_CUKUP",
            "reason": "Data candle tertutup kurang dari 60.",
            "score": None,
        }

    try:
        x = add_indicators(df)

    except Exception as exc:
        return {
            "status": "DATA_TIDAK_VALID",
            "reason": str(exc)[:200],
            "score": None,
        }

    x = x.dropna(
        subset=["ema20", "ema50", "rsi14", "atr_pct"]
    )

    if x.empty:
        return {
            "status": "DATA_TIDAK_VALID",
            "reason": "Indikator gagal dihitung.",
            "score": None,
        }

    last = x.iloc[-1]

    # Validasi menggunakan waktu candle ditutup,
    # bukan waktu candle mulai.
    now = pd.Timestamp.now(tz="UTC")
    closed_at = pd.Timestamp(last["candle_close_time"])

    age_seconds = (now - closed_at).total_seconds()

    if age_seconds < -120:
        return {
            "status": "WAKTU_DATA_TIDAK_VALID",
            "reason": "Waktu candle berada di masa depan.",
            "score": None,
        }

    age_minutes = max(0.0, age_seconds / 60)

    if age_minutes > max_age_minutes:
        return {
            "status": "DATA_KEDALUWARSA",
            "reason": (
                f"Candle terakhir ditutup {age_minutes:.0f} menit lalu."
            ),
            "score": None,
            "age_min": age_minutes,
        }

    # Skor arah, bukan sinyal entry.
    score = 0
    reasons = []

    if last.close > last.ema20 > last.ema50:
        score += 2
        reasons.append(
            "Harga di atas EMA20 dan EMA50: struktur bullish."
        )

    elif last.close < last.ema20 < last.ema50:
        score -= 2
        reasons.append(
            "Harga di bawah EMA20 dan EMA50: struktur bearish."
        )

    else:
        reasons.append(
            "EMA belum menunjukkan arah yang sejalan."
        )

    if last.rsi14 >= 60:
        score += 1
        reasons.append("Momentum RSI positif.")

    elif last.rsi14 <= 40:
        score -= 1
        reasons.append("Momentum RSI negatif.")

    else:
        reasons.append("Momentum RSI netral.")

    if (
        pd.notna(last.volume_ratio)
        and last.volume_ratio >= 1.5
    ):
        reasons.append(
            "Volume lebih besar dari 1,5 kali rata-rata 20 candle."
        )

    # Funding Rate hanya menjadi konteks risiko.
    funding = derivatives.get("funding_rate")

    if funding is not None:
        if funding > 0.0005:
            reasons.append(
                "Funding positif tinggi: posisi LONG berpotensi padat."
            )
        elif funding < -0.0005:
            reasons.append(
                "Funding negatif tinggi: posisi SHORT berpotensi padat."
            )

    # Batas ATR berikut masih heuristik awal.
    # Belum dikalibrasi dengan backtest per aset.
    volatility = float(last.atr_pct)

    if volatility >= 2.0:
        risk = "TINGGI"
    elif volatility >= 1.0:
        risk = "MENINGKAT"
    else:
        risk = "NORMAL"

    # Pergerakan satu candle yang ekstrem menaikkan risiko.
    hourly_return = float(last.return_1h_pct or 0)

    if abs(hourly_return) >= 2.5:
        risk = "TINGGI"
        reasons.append(
            "Pergerakan candle 1 jam ekstrem: waspada volatilitas."
        )

    if score >= 2:
        bias = "PANTAU BULLISH"
    elif score <= -2:
        bias = "PANTAU BEARISH"
    else:
        bias = "NETRAL / TUNGGU"

    return {
        "status": "OK",
        "bias": bias,
        "risk": risk,
        "score": score,
        "price": float(last.close),
        "rsi14": float(last.rsi14),
        "atr_pct": volatility,
        "volume_ratio": (
            None
            if pd.isna(last.volume_ratio)
            else float(last.volume_ratio)
        ),
        "funding_rate": funding,
        "open_interest": derivatives.get("open_interest"),
        "derivative_warnings": derivatives.get("warnings", []),
        "last_candle": last["timestamp"],
        "last_candle_close_time": closed_at,
        "age_min": age_minutes,
        "reasons": reasons,
        "indicators": x,
    }
