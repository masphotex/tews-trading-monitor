from __future__ import annotations

import os
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from streamlit_autorefresh import st_autorefresh
from dotenv import load_dotenv

from tews.alerts import send_telegram
from tews.analysis import assess_market
from tews.providers import WATCHLIST, fetch_derivatives, fetch_macro, fetch_ohlcv
from tews.regime import combine_daily_weekly

load_dotenv()

WITA = ZoneInfo("Asia/Makassar")
APP_VERSION = "1.0.0"

st.set_page_config(
    page_title="TEWS | Sistem Peringatan Dini Trading",
    page_icon="📡",
    layout="wide",
)

STATUS_LABELS = {
    "OK": "DATA VALID",
    "DATA_TIDAK_CUKUP": "DATA BELUM CUKUP",
    "DATA_TIDAK_VALID": "DATA TIDAK VALID",
    "DATA_KEDALUWARSA": "DATA KEDALUWARSA",
    "WAKTU_DATA_TIDAK_VALID": "WAKTU DATA TIDAK VALID",
    "ERROR": "GAGAL MENGAMBIL DATA",
}
REGIME_LABELS = {
    "EXPANSION": "EKSPANSI",
    "CONTRACTION": "KONTRAKSI",
    "ACCUMULATION_CANDIDATE": "KANDIDAT AKUMULASI",
    "DISTRIBUTION_CANDIDATE": "KANDIDAT DISTRIBUSI",
    "BULLISH_TREND": "TREN BULLISH",
    "BEARISH_TREND": "TREN BEARISH",
    "RANGE / TRANSISI": "RANGE / TRANSISI",
    "BELUM_DIKETAHUI": "BELUM DIKETAHUI",
}


@st.cache_data(ttl=20, show_spinner=False)
def cached_ohlcv(symbol: str, timeframe: str, limit: int) -> pd.DataFrame:
    return fetch_ohlcv(symbol, timeframe=timeframe, limit=limit)


@st.cache_data(ttl=30, show_spinner=False)
def cached_derivatives(symbol: str) -> dict:
    return fetch_derivatives(symbol)


@st.cache_data(ttl=900, show_spinner=False)
def cached_macro() -> dict:
    return fetch_macro()


def int_env(key: str, default: int, minimum: int, maximum: int) -> int:
    """Read numeric settings safely; invalid environment values fall back."""
    try:
        value = int(os.getenv(key, str(default)))
    except (TypeError, ValueError):
        value = default
    return min(max(value, minimum), maximum)


def secret_value(key: str) -> str:
    """Read local environment or Streamlit Community Cloud Secrets."""
    value = os.getenv(key, "").strip()
    if value:
        return value
    try:
        value = str(st.secrets.get(key, "")).strip()
    except Exception:
        value = ""
    return value


def number_text(value, digits: int = 2) -> str:
    if value is None:
        return "—"
    try:
        if pd.isna(value):
            return "—"
        return f"{float(value):,.{digits}f}"
    except (TypeError, ValueError):
        return "—"


def funding_text(value) -> str:
    if value is None or pd.isna(value):
        return "—"
    return f"{float(value) * 100:.4f}%"


def oi_text(value) -> str:
    if value is None or pd.isna(value):
        return "—"
    return f"${float(value):,.0f}"


def wita_text(value) -> str:
    if value is None:
        return "—"
    try:
        ts = pd.Timestamp(value)
    except (TypeError, ValueError, OverflowError):
        return "—"
    if pd.isna(ts):
        return "—"
    if ts.tzinfo is None:
        ts = ts.tz_localize("UTC")
    return ts.tz_convert(WITA).strftime("%d-%m-%Y %H:%M:%S")


def age_hours(timestamp) -> float | None:
    if timestamp is None:
        return None
    ts = pd.to_datetime(timestamp, utc=True, errors="coerce")
    if pd.isna(ts):
        return None
    return (pd.Timestamp.now(tz="UTC") - ts).total_seconds() / 3600


def regime_text(obj: dict, key: str = "regime") -> str:
    value = obj.get(key, "BELUM_DIKETAHUI") if isinstance(obj, dict) else "BELUM_DIKETAHUI"
    return REGIME_LABELS.get(value, value)


def get_candle_close_time(result: dict):
    direct = result.get("last_candle_close_time")
    if direct is not None and not pd.isna(direct):
        return direct
    frame = result.get("indicators")
    if isinstance(frame, pd.DataFrame) and not frame.empty:
        return frame.iloc[-1].get("candle_close_time")
    return None


st.title("Trading Early Warning System")
st.caption(
    "Pemantauan multi-pasar · OKX Perpetual · Emas · Forex · "
    "Analisis H1 + Daily + Weekly · Zona waktu WITA"
)
st.warning(
    "TEWS adalah alat pemantauan dan penyaring setup, bukan penasihat investasi "
    "atau mesin eksekusi. Tidak ada order otomatis."
)

with st.sidebar:
    st.header("Panel Kontrol")
    selected = st.multiselect(
        "Aset kripto yang dipantau",
        list(WATCHLIST),
        default=list(WATCHLIST),
    )
    auto_refresh = st.toggle("Penyegaran otomatis", value=True)
    refresh_seconds = st.select_slider(
        "Interval penyegaran",
        options=[30, 60, 120, 300],
        value=60,
        format_func=lambda value: f"{value} detik",
    )
    refresh = st.button("Perbarui sekarang", type="primary", use_container_width=True)
    st.caption(
        "Cache H1/Daily/Weekly berlaku 20 detik, derivatives 30 detik, "
        "dan data makro 15 menit. Tombol manual menghapus cache."
    )
    st.divider()
    st.subheader("Sumber Data")
    st.write("Kripto: OKX Public SWAP API")
    st.write("Makro: Yahoo Finance (proksi, dapat tertunda)")
    st.write("Eksekusi order: Nonaktif")

if refresh:
    st.cache_data.clear()
if auto_refresh:
    st_autorefresh(interval=refresh_seconds * 1000, key="tews_auto_refresh_v1")

max_h1_age = int_env("MAX_CRYPTO_DATA_AGE_MINUTES", 90, 15, 360)
max_macro_age = int_env("MAX_MACRO_DATA_AGE_HOURS", 30, 1, 168)
market_results: list[tuple[str, dict]] = []
regime_results: list[tuple[str, dict]] = []
frames: dict[str, pd.DataFrame] = {}
summary_rows: list[dict] = []
alerts: list[str] = []

with st.spinner("Mengambil dan memvalidasi data pasar H1, Daily, dan Weekly..."):
    for symbol in selected:
        try:
            h1 = cached_ohlcv(symbol, "1h", 250)
            derivatives = cached_derivatives(symbol)
            h1_result = assess_market(h1, derivatives, max_age_minutes=max_h1_age)
        except Exception as exc:
            h1 = pd.DataFrame()
            derivatives = {"warnings": []}
            h1_result = {"status": "ERROR", "reason": str(exc)[:180]}

        if h1_result.get("status") == "OK":
            indicators = h1_result.get("indicators")
            if isinstance(indicators, pd.DataFrame) and not indicators.empty:
                frames[symbol] = indicators

        daily_frame = pd.DataFrame()
        weekly_frame = pd.DataFrame()
        regime_fetch_error = None
        try:
            # OKX supports 1Dutc/1Wutc candles; 260 rows allow EMA200 warm-up.
            daily_frame = cached_ohlcv(symbol, "1d", 260)
            weekly_frame = cached_ohlcv(symbol, "1w", 260)
        except Exception as exc:
            regime_fetch_error = str(exc)[:180]

        combined = combine_daily_weekly(
            daily_frame,
            weekly_frame,
            intraday_risk=h1_result.get("risk") if h1_result.get("status") == "OK" else "UNKNOWN",
        )
        if regime_fetch_error:
            combined["fetch_error"] = regime_fetch_error
            combined["signal"] = "WAIT"
            combined["status"] = "DATA_TIDAK_SIAP"
            combined["reasons"] = ["Gagal mengambil candle Daily/Weekly: " + regime_fetch_error]

        market_results.append((symbol, h1_result))
        regime_results.append((symbol, combined))

        daily = combined.get("daily", {})
        weekly = combined.get("weekly", {})
        summary_rows.append({
            "Aset": symbol,
            "Data H1": STATUS_LABELS.get(h1_result.get("status"), h1_result.get("status", "UNKNOWN")),
            "Arah H1": h1_result.get("bias", "—"),
            "Risiko H1": h1_result.get("risk", "—"),
            "Regime Daily": regime_text(daily),
            "Trend Daily": daily.get("trend", "—"),
            "Regime Weekly": regime_text(weekly),
            "Trend Weekly": weekly.get("trend", "—"),
            "Setup": combined.get("signal", "WAIT"),
            "Harga H1": h1_result.get("price"),
        })

try:
    macro = cached_macro()
except Exception as exc:
    macro = {}
    st.error(f"Gagal mengambil data makro: {str(exc)[:180]}")

snapshot_time = datetime.now(WITA)
st.caption("Pembaruan dashboard (WITA): **" + snapshot_time.strftime("%d-%m-%Y %H:%M:%S") + "**")

st.subheader("1 · Ringkasan Multi-Timeframe")
if not selected:
    st.info("Pilih minimal satu aset kripto di Panel Kontrol.")
elif summary_rows:
    st.dataframe(pd.DataFrame(summary_rows), use_container_width=True, hide_index=True)

for (symbol, h1_result), (_, combined) in zip(market_results, regime_results):
    with st.container(border=True):
        st.markdown(f"### {symbol}")
        status = h1_result.get("status")
        st.write("**Status H1:** " + STATUS_LABELS.get(status, status or "TIDAK DIKETAHUI"))
        if status != "OK":
            st.warning(h1_result.get("reason", "Data H1 belum dapat divalidasi."))
        else:
            col1, col2, col3 = st.columns(3)
            with col1:
                st.metric("Harga terakhir", number_text(h1_result.get("price"), 2))
                st.metric("Arah H1", h1_result.get("bias", "—"))
            with col2:
                st.metric("RSI (14)", number_text(h1_result.get("rsi14"), 1))
                st.metric("ATR (%) H1", number_text(h1_result.get("atr_pct"), 2))
            with col3:
                st.metric("Risiko H1", h1_result.get("risk", "—"))
                st.metric("Rasio volume", number_text(h1_result.get("volume_ratio"), 2))

            col4, col5 = st.columns(2)
            with col4:
                st.write("**Funding Rate:** " + funding_text(h1_result.get("funding_rate")))
                st.caption("Waktu funding: " + wita_text(h1_result.get("funding_timestamp")))
            with col5:
                st.write("**Open Interest:** " + oi_text(h1_result.get("open_interest")))
                st.caption("Waktu OI: " + wita_text(h1_result.get("open_interest_timestamp")))
            st.caption("Candle H1 ditutup (WITA): " + wita_text(get_candle_close_time(h1_result)))
            st.caption("Usia candle H1: " + number_text(h1_result.get("age_min"), 1) + " menit")

        st.divider()
        st.markdown("**Market Regime — Weekly sebagai arah utama, Daily sebagai timing**")
        daily = combined.get("daily", {})
        weekly = combined.get("weekly", {})
        c1, c2, c3 = st.columns(3)
        with c1:
            st.metric("Regime Weekly", regime_text(weekly))
            st.caption("Trend: " + weekly.get("trend", "UNKNOWN"))
            st.caption("Status data: " + STATUS_LABELS.get(weekly.get("status"), weekly.get("status", "UNKNOWN")))
        with c2:
            st.metric("Regime Daily", regime_text(daily))
            st.caption("Trend: " + daily.get("trend", "UNKNOWN"))
            st.caption("Status data: " + STATUS_LABELS.get(daily.get("status"), daily.get("status", "UNKNOWN")))
        with c3:
            signal = combined.get("signal", "WAIT")
            st.metric("Setup TEWS", signal)
            st.caption("Bias: " + combined.get("bias", "—"))
            st.caption("Status: " + combined.get("status", "—"))

        with st.expander("Alasan analisis dan validasi"):
            for reason in combined.get("reasons", []):
                st.write("• " + reason)
            for timeframe_name, timeframe_data in (("Daily", daily), ("Weekly", weekly)):
                if timeframe_data.get("reasons"):
                    st.markdown(f"**{timeframe_name}**")
                    for reason in timeframe_data["reasons"]:
                        st.write("• " + reason)
            for warning in h1_result.get("derivative_warnings", []):
                st.warning(warning)

        if status != "OK":
            alerts.append(f"{symbol}: H1 {status} — {h1_result.get('reason', 'Data tidak valid')}")
        elif h1_result.get("risk") == "TINGGI":
            alerts.append(f"{symbol}: RISIKO H1 TINGGI — {h1_result.get('bias')}")
        if combined.get("signal") in {"BUY_SETUP", "SELL_SETUP"}:
            alerts.append(f"{symbol}: {combined.get('signal')} | Weekly + Daily searah | Bias {combined.get('bias')}")
        if combined.get("status") != "OK":
            alerts.append(f"{symbol}: SETUP DIBLOKIR — data Daily/Weekly belum valid atau belum cukup.")

with st.expander("Tabel detail aset"):
    if summary_rows:
        st.dataframe(pd.DataFrame(summary_rows), use_container_width=True, hide_index=True)

st.subheader("2 · Pemantauan Makro Global")
macro_rows = []
for name, item in macro.items():
    ts = item.get("timestamp")
    age = age_hours(ts)
    value = item.get("value")
    available = value is not None and pd.notna(value)
    valid = available and age is not None and 0 <= age <= max_macro_age
    macro_rows.append({
        "Instrumen": name,
        "Harga Terakhir": value,
        "Waktu Data WITA": wita_text(ts),
        "Usia Data (jam)": round(age, 1) if age is not None else None,
        "Validasi": "OK" if valid else "KEDALUWARSA / TIDAK TERSEDIA",
        "Catatan": item.get("error") or ("Timestamp diasumsikan UTC" if item.get("timestamp_assumed_utc") else "—"),
    })
if macro_rows:
    st.dataframe(pd.DataFrame(macro_rows), use_container_width=True, hide_index=True)
else:
    st.warning("Data makro belum tersedia.")
st.caption(
    "GC=F adalah proksi futures emas, bukan spot XAU/USD. DX-Y.NYB adalah proksi DXY. "
    "Yahoo Finance dapat tertunda dan bukan feed institusional real-time."
)

st.subheader("3 · Grafik Teknikal H1")
if frames:
    chart_symbol = st.selectbox("Pilih grafik aset", list(frames))
    frame = frames[chart_symbol]
    fig = go.Figure()
    fig.add_trace(go.Candlestick(
        x=frame["timestamp"], open=frame["open"], high=frame["high"],
        low=frame["low"], close=frame["close"], name="Harga H1",
    ))
    for column, label in (("ema20", "EMA 20"), ("ema50", "EMA 50")):
        if column in frame:
            fig.add_trace(go.Scatter(x=frame["timestamp"], y=frame[column], name=label))
    fig.update_layout(
        height=480,
        xaxis_rangeslider_visible=False,
        margin=dict(l=10, r=10, t=30, b=10),
        legend=dict(orientation="h"),
    )
    st.plotly_chart(fig, use_container_width=True)
    selected_result = dict(market_results).get(chart_symbol, {})
    st.caption("Candle H1 terakhir ditutup (WITA): " + wita_text(get_candle_close_time(selected_result)))
else:
    st.info("Grafik belum tersedia karena data H1 belum lolos validasi.")

st.subheader("4 · Peringatan dan Kontrol Risiko")
if alerts:
    for alert in alerts:
        st.warning(alert)
else:
    st.info("Tidak ada setup atau peringatan aktif yang terdeteksi. Ini bukan konfirmasi bahwa pasar aman.")

if st.button("Kirim ringkasan ke Telegram"):
    if not alerts:
        st.info("Tidak ada peringatan atau setup untuk dikirim.")
    else:
        message = "TEWS — RINGKASAN PASAR\nWaktu WITA: " + snapshot_time.strftime("%d-%m-%Y %H:%M:%S") + "\n\n" + "\n".join(alerts)
        ok, response_message = send_telegram(
            message,
            token=secret_value("TELEGRAM_BOT_TOKEN"),
            chat_id=secret_value("TELEGRAM_CHAT_ID"),
        )
        st.success(response_message) if ok else st.warning(response_message)

with st.expander("5 · Metodologi, validasi, dan batasan"):
    st.markdown("""
**Sumber dan perhitungan**
- H1, Daily, Weekly, Funding Rate, dan Open Interest berasal dari OKX Public SWAP API.
- Daily/Weekly memakai candle UTC (`1Dutc` dan `1Wutc`); hanya candle `confirm=1` yang digunakan.
- EMA20/50/200, RSI14, ATR14, rasio volume, dan breakout/breakdown 20 candle dihitung dari candle tertutup.
- Weekly menjadi penentu arah utama; Daily menjadi timeframe setup; risiko H1 tinggi memblokir setup.
- BUY_SETUP/SELL_SETUP adalah kondisi pantauan, bukan rekomendasi entry atau jaminan profit.

**Yang belum tersedia**
- Historical Open Interest, CVD, liquidation heatmap, order-book imbalance, ETF flows, on-chain metrics, kalender ekonomi, backtest, dan persistent signal history.
- Belum ada perhitungan entry, stop-loss, take-profit, position sizing, atau risk-per-trade yang sudah diuji.
- Klasifikasi akumulasi/distribusi hanya kandidat berbasis struktur EMA, bukan bukti aktivitas institusi.

**Pengamanan keputusan**
- Data H1 kedaluwarsa, data D/W di bawah 210 candle, atau timestamp tidak valid akan memblokir setup.
- Ambang risiko masih heuristik dan belum dikalibrasi melalui backtest per aset/timeframe.
- Sistem hanya memakai endpoint publik. Tidak ada API key exchange, akses saldo, order, atau eksekusi otomatis.
- Data makro Yahoo Finance adalah proksi dan dapat tertunda.
""")

st.caption(
    f"TEWS v{APP_VERSION} · OKX Public Data · Daily + Weekly Regime · "
    "WITA · Read-only / Manual review"
)
