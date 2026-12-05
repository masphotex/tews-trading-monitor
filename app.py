
from __future__ import annotations

import os
from datetime import datetime, timezone

from dotenv import load_dotenv
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from streamlit_autorefresh import st_autorefresh

from tews.providers import WATCHLIST, fetch_crypto, fetch_macro
from tews.analysis import assess_market
from tews.alerts import send_telegram

load_dotenv()

st.set_page_config(
    page_title="TEWS | Sistem Peringatan Dini Trading",
    page_icon="📡",
    layout="wide",
)

st.title("Trading Early Warning System")
st.caption(
    "Pemantauan multi-pasar · Kripto OKX + Emas + Forex · "
    "Timeframe 1 Jam · Hanya Pemantauan"
)

st.warning(
    "Hanya untuk pemantauan informasi. Tidak ada order yang dibuat "
    "dan tidak menggunakan izin trading akun exchange."
)


@st.cache_data(ttl=900, show_spinner=False)
def cached_macro():
    return fetch_macro()


with st.sidebar:
    st.header("Panel Kontrol")

    selected = st.multiselect(
        "Daftar pantauan kripto",
        list(WATCHLIST),
        default=list(WATCHLIST),
        format_func=lambda x: x,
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
        "Data kripto diperbarui otomatis. "
        "Data makro disimpan dalam cache selama 15 menit. "
        "Pembaruan menggunakan polling, bukan streaming langsung."
    )

    st.divider()
    st.subheader("Sumber Data")
    st.write("Kripto: OKX Public SWAP API")
    st.write("Makro: Yahoo Finance")
    st.write("Eksekusi trading: Dinonaktifkan")


if refresh:
    cached_macro.clear()

if auto_refresh:
    st_autorefresh(
        interval=refresh_seconds * 1000,
        key="tews_auto_refresh",
    )


rows, frames, errors = [], {}, []

max_age = int(
    os.getenv("MAX_CRYPTO_DATA_AGE_MINUTES", "90")
)

for symbol in selected:
    try:
        df, deriv = fetch_crypto(symbol, "1h", 250)

        result = assess_market(df, deriv, max_age)

        frames[symbol] = result.get("indicators")

        rows.append({
            "Pasar": symbol,
            "Status": result.get("status"),
            "Arah": result.get("bias", "—"),
            "Risiko": result.get("risk", "—"),
            "Harga": result.get("price"),
            "RSI": result.get("rsi14"),
            "ATR %": result.get("atr_pct"),
            "Funding": result.get("funding_rate"),
            "Open Interest": result.get("open_interest"),
            "Alasan": result.get(
                "reason",
                "; ".join(result.get("reasons", [])),
            ),
        })

    except Exception as exc:
        errors.append(f"{symbol}: {exc}")

        rows.append({
            "Pasar": symbol,
            "Status": "DATA TIDAK TERSEDIA",
            "Arah": "—",
            "Risiko": "TIDAK DIKETAHUI",
            "Alasan": str(exc)[:150],
        })


macro = cached_macro()

st.session_state.snapshot = {
    "rows": rows,
    "frames": frames,
    "macro": macro,
    "errors": errors,
    "time": datetime.now(timezone.utc),
}

snap = st.session_state.snapshot

st.caption(
    "Pembaruan terakhir: "
    f"{snap['time'].strftime('%d-%m-%Y %H:%M:%S UTC')}"
)

st.subheader("1 · Kondisi Pasar Kripto")

if snap["rows"]:
    table = pd.DataFrame(snap["rows"])
    st.dataframe(
        table,
        use_container_width=True,
        hide_index=True,
    )
else:
    st.info("Pilih minimal satu aset kripto di panel kontrol.")


st.subheader("2 · Pemantauan Makro Global")

macro_rows = []

max_macro_age = int(
    os.getenv("MAX_MACRO_DATA_AGE_HOURS", "30")
)

for name, item in snap["macro"].items():
    ts = item.get("timestamp")

    age_h = (
        (datetime.now(timezone.utc) - ts).total_seconds() / 3600
        if ts else None
    )

    valid = (
        item.get("value") is not None
        and age_h is not None
        and age_h <= max_macro_age
    )

    macro_rows.append({
        "Instrumen": name,
        "Harga Terakhir": item.get("value"),
        "Waktu UTC": (
            ts.strftime("%d-%m-%Y %H:%M") if ts else "—"
        ),
        "Usia Data (jam)": (
            round(age_h, 1) if age_h is not None else None
        ),
        "Validasi": "OK" if valid else "KEDALUWARSA / TIDAK TERSEDIA",
    })

st.dataframe(
    pd.DataFrame(macro_rows),
    use_container_width=True,
    hide_index=True,
)

st.caption(
    "Instrumen makro merupakan proksi pasar, bukan semuanya harga spot. "
    "Data Yahoo Finance dapat mengalami keterlambatan atau tidak lengkap."
)


st.subheader("3 · Analisis Teknikal")

if snap["frames"]:
    symbol = st.selectbox(
        "Pilih grafik aset",
        list(snap["frames"]),
    )

    frame = snap["frames"].get(symbol)

    if frame is not None and not frame.empty:
        fig = go.Figure()

        fig.add_trace(
            go.Candlestick(
                x=frame.timestamp,
                open=frame.open,
                high=frame.high,
                low=frame.low,
                close=frame.close,
                name="Harga",
            )
        )

        fig.add_trace(
            go.Scatter(
                x=frame.timestamp,
                y=frame.ema20,
                name="EMA 20",
            )
        )

        fig.add_trace(
            go.Scatter(
                x=frame.timestamp,
                y=frame.ema50,
                name="EMA 50",
            )
        )

        fig.update_layout(
            height=520,
            xaxis_rangeslider_visible=False,
            margin=dict(l=10, r=10, t=30, b=10),
        )

        st.plotly_chart(fig, use_container_width=True)

        latest = frame.iloc[-1]

        if pd.notna(latest.volume_ratio):
            st.write(
                f"RSI(14): **{latest.rsi14:.1f}** · "
                f"ATR(14): **{latest.atr_pct:.2f}%** · "
                f"Rasio Volume: **{latest.volume_ratio:.2f}**"
            )
        else:
            st.write(
                f"RSI(14): **{latest.rsi14:.1f}** · "
                f"ATR(14): **{latest.atr_pct:.2f}%**"
            )


st.subheader("4 · Peringatan & Kontrol Risiko")

alerts = []

for r in snap["rows"]:
    if r.get("Status") != "OK":
        alerts.append(
            f"{r['Pasar']}: {r.get('Status')} — {r.get('Alasan')}"
        )

    elif r.get("Risiko") == "HIGH":
        alerts.append(
            f"{r['Pasar']}: RISIKO TINGGI — "
            f"{r.get('Arah')}; {r.get('Alasan')}"
        )

if alerts:
    for alert in alerts:
        st.error(alert)
else:
    st.success(
        "Tidak ada peringatan risiko tinggi atau data tidak valid "
        "pada pembaruan terakhir. Ini bukan rekomendasi trading."
    )

if st.button("Kirim peringatan ke Telegram"):
    if alerts:
        ok, msg = send_telegram(
            "TEWS ALERT\n" + "\n".join(alerts)
        )

        if ok:
            st.success(msg)
        else:
            st.warning(msg)
    else:
        st.info("Tidak ada peringatan untuk dikirim.")


with st.expander("5 · Validasi, Batasan & Pengembangan Berikutnya"):
    st.markdown("""
- Candle kripto ditolak sebagai data kedaluwarsa jika candle terakhir melewati batas usia yang ditentukan.
- Data pasar kripto menggunakan endpoint publik OKX SWAP.
- Data makro diperiksa berdasarkan nilai kosong dan usia data.
- Yahoo Finance merupakan sumber praktis, bukan feed institusional real-time.
- Funding Rate dan Open Interest menggunakan data terbaik yang tersedia. Data kosong tidak dibuat-buat.
- CVD, liquidation heatmap, cakupan seluruh exchange, kalender ekonomi, dan klasifikasi berita terverifikasi belum diterapkan.
- Skor saat ini merupakan penilaian berbasis aturan, bukan model prediksi yang telah divalidasi secara statistik.
- Tidak ada eksekusi order, akses akun, API secret, leverage, atau perhitungan ukuran posisi.
""")

st.caption(
    "TEWS v0.4 · Data publik OKX · Pembaruan otomatis · "
    "Hanya pemantauan · Untuk riset dan kesadaran risiko."
)
