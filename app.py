from __future__ import annotations

import os
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from dotenv import load_dotenv
from streamlit_autorefresh import st_autorefresh

from tews.providers import WATCHLIST, fetch_crypto, fetch_macro
from tews.analysis import assess_market
from tews.alerts import send_telegram

load_dotenv()

WITA = ZoneInfo("Asia/Makassar")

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


def number_text(value, digits=2):
    if value is None or pd.isna(value):
        return "—"
    return f"{float(value):,.{digits}f}"


def funding_text(value):
    if value is None or pd.isna(value):
        return "—"
    return f"{float(value) * 100:.4f}%"


def oi_text(value):
    if value is None or pd.isna(value):
        return "—"
    return f"${float(value):,.0f}"


def wita_text(value):
    """Format waktu menjadi WITA. Timestamp tanpa zona dianggap UTC."""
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


def _has_time_value(value):
    if value is None:
        return False
    try:
        return not bool(pd.isna(value))
    except (TypeError, ValueError):
        return False


def get_candle_close_time(data):
    """Ambil waktu tutup candle dengan fallback untuk candle 1 jam.

    Prioritas:
    1. last_candle_close_time dari hasil assess_market.
    2. candle_close_time dari baris terakhir DataFrame.
    3. timestamp pembukaan candle + 1 jam.

    Fallback nomor 3 mengasumsikan timestamp adalah waktu pembukaan candle UTC
    dan timeframe yang dipakai TEWS adalah 1h.
    """
    latest = None

    if isinstance(data, dict):
        direct_time = data.get("last_candle_close_time")
        if _has_time_value(direct_time):
            return direct_time

        frame = data.get("indicators")
        if isinstance(frame, pd.DataFrame) and not frame.empty:
            latest = frame.iloc[-1]

    elif isinstance(data, pd.DataFrame):
        if not data.empty:
            latest = data.iloc[-1]

    elif isinstance(data, pd.Series):
        latest = data

    if latest is None:
        return None

    close_time = latest.get("candle_close_time")
    if _has_time_value(close_time):
        return close_time

    open_time = latest.get("timestamp")
    if not _has_time_value(open_time):
        return None

    parsed_open_time = pd.to_datetime(open_time, utc=True, errors="coerce")
    if pd.isna(parsed_open_time):
        return None

    return parsed_open_time + pd.Timedelta(hours=1)


st.title("Trading Early Warning System")

st.caption(
    "Pemantauan multi-pasar · OKX Perpetual · Emas · Forex · "
    "Timeframe utama 1 jam · Zona waktu WITA"
)

st.warning(
    "TEWS hanya untuk pemantauan dan analisis. "
    "Tidak melakukan transaksi otomatis dan bukan jaminan profit."
)


@st.cache_data(ttl=900, show_spinner=False)
def cached_macro():
    return fetch_macro()


with st.sidebar:
    st.header("Panel Kontrol")

    selected = st.multiselect(
        "Aset kripto yang dipantau",
        list(WATCHLIST),
        default=list(WATCHLIST),
    )

    auto_refresh = st.toggle(
        "Penyegaran otomatis",
        value=True,
    )

    refresh_seconds = st.select_slider(
        "Interval penyegaran",
        options=[30, 60, 120, 300],
        value=60,
        format_func=lambda x: f"{x} detik",
    )

    refresh = st.button(
        "Perbarui sekarang",
        type="primary",
        use_container_width=True,
    )

    st.caption(
        "Data kripto diambil ulang setiap aplikasi dijalankan. "
        "Data makro disimpan sementara selama 15 menit, "
        "kecuali saat tombol Perbarui sekarang ditekan."
    )

    st.divider()
    st.subheader("Sumber Data")
    st.write("Kripto: OKX Public SWAP API")
    st.write("Makro: Yahoo Finance")
    st.write("Eksekusi order: Nonaktif")


if refresh:
    cached_macro.clear()

if auto_refresh:
    st_autorefresh(
        interval=refresh_seconds * 1000,
        key="tews_auto_refresh",
    )


max_age = int(os.getenv("MAX_CRYPTO_DATA_AGE_MINUTES", "90"))

rows = []
market_results = []
frames = {}
errors = []

with st.spinner("Mengambil dan memvalidasi data pasar..."):
    for symbol in selected:
        try:
            df, derivatives = fetch_crypto(
                symbol,
                timeframe="1h",
                limit=250,
            )

            result = assess_market(
                df,
                derivatives,
                max_age_minutes=max_age,
            )

            market_results.append((symbol, result))

            if result.get("status") == "OK":
                indicators = result.get("indicators")
                if isinstance(indicators, pd.DataFrame) and not indicators.empty:
                    frames[symbol] = indicators

            rows.append({
                "Pasar": symbol,
                "Status": STATUS_LABELS.get(
                    result.get("status"),
                    result.get("status", "TIDAK DIKETAHUI"),
                ),
                "Arah": result.get("bias", "—"),
                "Risiko": result.get("risk", "—"),
                "Harga": result.get("price"),
                "RSI": result.get("rsi14"),
                "ATR %": result.get("atr_pct"),
                "Funding Rate": result.get("funding_rate"),
                "Open Interest USD": result.get("open_interest"),
                "Usia Data (menit)": result.get("age_min"),
                "Waktu Candle Tutup WITA": wita_text(
                    get_candle_close_time(result)
                ),
                "Alasan": "; ".join(result.get("reasons", []))
                or result.get("reason", "—"),
            })

        except Exception as exc:
            message = str(exc)[:180]
            errors.append(f"{symbol}: {message}")

            result = {
                "status": "ERROR",
                "reason": message,
            }

            market_results.append((symbol, result))

            rows.append({
                "Pasar": symbol,
                "Status": "GAGAL MENGAMBIL DATA",
                "Arah": "—",
                "Risiko": "TIDAK DIKETAHUI",
                "Alasan": message,
            })


try:
    macro = cached_macro()
except Exception as exc:
    macro = {}
    st.error(f"Gagal mengambil data makro: {str(exc)[:180]}")


snapshot_time = datetime.now(WITA)

st.caption(
    "Pembaruan dashboard terakhir (WITA): "
    f"**{snapshot_time.strftime('%d-%m-%Y %H:%M:%S')}**"
)

st.subheader("1 · Kondisi Pasar Kripto")

if refresh:
    st.success("Permintaan pembaruan manual telah dijalankan.")

if not market_results:
    st.info("Pilih minimal satu aset kripto di Panel Kontrol.")

for symbol, result in market_results:
    with st.container(border=True):
        st.markdown(f"### {symbol}")

        status = result.get("status")
        st.write(
            f"**Status data:** "
            f"{STATUS_LABELS.get(status, status or 'TIDAK DIKETAHUI')}"
        )

        if status != "OK":
            st.warning(
                result.get("reason", "Data belum dapat divalidasi.")
            )
            continue

        col1, col2 = st.columns(2)

        with col1:
            st.metric(
                "Harga terakhir",
                number_text(result.get("price"), 2),
            )

            st.metric(
                "Arah pasar",
                result.get("bias", "—"),
            )

            st.metric(
                "RSI (14)",
                number_text(result.get("rsi14"), 1),
            )

        with col2:
            st.metric(
                "Tingkat risiko",
                result.get("risk", "—"),
            )

            st.metric(
                "ATR (%)",
                number_text(result.get("atr_pct"), 2),
            )

            st.metric(
                "Rasio volume",
                number_text(result.get("volume_ratio"), 2),
            )

        col3, col4 = st.columns(2)

        with col3:
            st.write(
                "**Funding Rate:** "
                + funding_text(result.get("funding_rate"))
            )

        with col4:
            st.write(
                "**Open Interest:** "
                + oi_text(result.get("open_interest"))
            )

        st.caption(
            "Candle terakhir ditutup (WITA): "
            + wita_text(get_candle_close_time(result))
        )

        st.caption(
            "Usia candle setelah penutupan: "
            + number_text(result.get("age_min"), 1)
            + " menit"
        )

        with st.expander("Alasan analisis"):
            for reason in result.get("reasons", []):
                st.write(f"• {reason}")

            for warning in result.get("derivative_warnings", []):
                st.warning(warning)


with st.expander("Tabel lengkap seluruh aset"):
    if rows:
        st.dataframe(
            pd.DataFrame(rows),
            use_container_width=True,
            hide_index=True,
        )


st.subheader("2 · Pemantauan Makro Global")

macro_rows = []
max_macro_age = int(os.getenv("MAX_MACRO_DATA_AGE_HOURS", "30"))

for name, item in macro.items():
    raw_timestamp = item.get("timestamp")

    if raw_timestamp is not None:
        ts_utc = pd.to_datetime(
            raw_timestamp,
            utc=True,
            errors="coerce",
        )
    else:
        ts_utc = pd.NaT

    age_hours = (
        (pd.Timestamp.now(tz="UTC") - ts_utc).total_seconds() / 3600
        if not pd.isna(ts_utc)
        else None
    )

    value = item.get("value")
    value_available = value is not None and not pd.isna(value)

    valid = (
        value_available
        and age_hours is not None
        and 0 <= age_hours <= max_macro_age
    )

    macro_rows.append({
        "Instrumen": name,
        "Harga Terakhir": value,
        "Waktu Data WITA": wita_text(raw_timestamp),
        "Usia Data (jam)": (
            round(age_hours, 1)
            if age_hours is not None else None
        ),
        "Validasi": "OK" if valid else "KEDALUWARSA / TIDAK TERSEDIA",
    })

if macro_rows:
    st.dataframe(
        pd.DataFrame(macro_rows),
        use_container_width=True,
        hide_index=True,
    )
else:
    st.warning("Data makro belum tersedia.")

st.caption(
    "Data Gold, EUR/USD, DXY, VIX, dan WTI merupakan proksi pasar "
    "dari Yahoo Finance. Data ini tidak dijamin real-time."
)


st.subheader("3 · Analisis Teknikal")

if frames:
    chart_symbol = st.selectbox(
        "Pilih grafik aset",
        list(frames),
    )

    frame = frames.get(chart_symbol)

    if isinstance(frame, pd.DataFrame) and not frame.empty:
        required_columns = {"timestamp", "open", "high", "low", "close"}
        missing_columns = required_columns.difference(frame.columns)

        if missing_columns:
            st.warning(
                "Grafik tidak dapat ditampilkan. Kolom data tidak tersedia: "
                + ", ".join(sorted(missing_columns))
            )
        else:
            fig = go.Figure()

            fig.add_trace(
                go.Candlestick(
                    x=frame["timestamp"],
                    open=frame["open"],
                    high=frame["high"],
                    low=frame["low"],
                    close=frame["close"],
                    name="Harga",
                )
            )

            if "ema20" in frame.columns:
                fig.add_trace(
                    go.Scatter(
                        x=frame["timestamp"],
                        y=frame["ema20"],
                        name="EMA 20",
                    )
                )

            if "ema50" in frame.columns:
                fig.add_trace(
                    go.Scatter(
                        x=frame["timestamp"],
                        y=frame["ema50"],
                        name="EMA 50",
                    )
                )

            fig.update_layout(
                height=480,
                xaxis_rangeslider_visible=False,
                margin=dict(l=10, r=10, t=30, b=10),
                legend=dict(orientation="h"),
            )

            st.plotly_chart(
                fig,
                use_container_width=True,
            )

            st.caption(
                "Candle terakhir pada grafik ditutup (WITA): "
                + wita_text(get_candle_close_time(frame))
            )
else:
    st.info(
        "Grafik belum tersedia karena data belum lolos validasi."
    )


st.subheader("4 · Peringatan dan Kontrol Risiko")

alerts = []

for symbol, result in market_results:
    status = result.get("status")

    if status != "OK":
        alerts.append(
            f"{symbol}: "
            f"{STATUS_LABELS.get(status, status)} — "
            f"{result.get('reason', 'Data tidak valid')}"
        )

    elif result.get("risk") == "TINGGI":
        alerts.append(
            f"{symbol}: RISIKO TINGGI — "
            f"{result.get('bias')}; "
            + "; ".join(result.get("reasons", []))
        )

if alerts:
    for alert in alerts:
        st.error(alert)
else:
    st.success(
        "Tidak ada peringatan risiko tinggi pada data yang lolos validasi. "
        "Ini bukan konfirmasi bahwa kondisi pasar aman."
    )


if st.button("Kirim peringatan ke Telegram"):
    if alerts:
        ok, message = send_telegram(
            "TEWS - PERINGATAN PASAR\n"
            + "\n".join(alerts)
        )

        if ok:
            st.success(message)
        else:
            st.warning(message)
    else:
        st.info("Tidak ada peringatan untuk dikirim.")


with st.expander("5 · Validasi dan batasan sistem"):
    st.markdown("""
- Data kripto berasal dari OKX Public SWAP API.
- Analisis hanya menggunakan candle yang sudah ditutup.
- Usia data dihitung dari waktu penutupan candle terakhir.
- RSI, EMA, ATR, dan rasio volume dihitung dari data candle tertutup.
- Funding Rate dan Open Interest ditampilkan sebagai konteks tambahan.
- Perubahan historis Open Interest belum dianalisis.
- CVD, liquidation heatmap, order book imbalance, dan kalender ekonomi belum tersedia.
- Label PANTAU BULLISH dan PANTAU BEARISH bukan sinyal entry otomatis.
- Ambang risiko ATR masih berupa aturan awal dan belum dikalibrasi dengan backtest.
- Data makro Yahoo Finance dapat tertunda.
- Tidak ada order otomatis, pengelolaan posisi, atau akses saldo exchange.
- Semua hasil perlu diverifikasi sebelum digunakan untuk keputusan trading.
""")

st.caption(
    "TEWS v0.5 · OKX Public Data · Pembaruan otomatis · "
    "Zona waktu WITA · Hanya pemantauan"
)
