"""Standalone diagnostic page for public OKX endpoints (legacy filename)."""
import streamlit as st
import requests

st.set_page_config(page_title="TEWS - OKX API Test", layout="wide")
st.title("TEWS — Diagnostik API Publik OKX")
st.caption("Tes ini hanya memeriksa keterjangkauan endpoint publik; tidak memakai API key.")

BASE_URL = "https://www.okx.com"
INST_ID = "BTC-USDT-SWAP"
TESTS = [
    ("Ticker / Harga BTC", "/api/v5/market/ticker", {"instId": INST_ID}),
    ("Open Interest", "/api/v5/public/open-interest", {"instType": "SWAP", "instId": INST_ID}),
    ("Funding Rate", "/api/v5/public/funding-rate", {"instId": INST_ID}),
    ("Candlestick H1", "/api/v5/market/candles", {"instId": INST_ID, "bar": "1H", "limit": "5"}),
    ("Candlestick Daily UTC", "/api/v5/market/candles", {"instId": INST_ID, "bar": "1Dutc", "limit": "5"}),
    ("Candlestick Weekly UTC", "/api/v5/market/candles", {"instId": INST_ID, "bar": "1Wutc", "limit": "5"}),
]

session = requests.Session()
session.headers.update({"User-Agent": "TEWS-OKX-Diagnostic/1.0"})
results = []
for name, path, params in TESTS:
    st.divider()
    st.subheader(name)
    try:
        response = session.get(BASE_URL + path, params=params, timeout=(5, 20))
        try:
            payload = response.json()
        except ValueError:
            payload = None
        ok = response.status_code == 200 and isinstance(payload, dict) and str(payload.get("code")) == "0"
        st.write("HTTP Status:", response.status_code)
        if ok:
            st.success("BERHASIL")
        else:
            st.error("GAGAL")
        if payload is not None:
            st.json(payload)
        else:
            st.code(response.text[:1000])
        results.append((name, ok))
    except requests.RequestException as exc:
        st.error(f"Koneksi gagal: {str(exc)[:180]}")
        results.append((name, False))

st.divider()
passed = sum(ok for _, ok in results)
st.metric("Endpoint berhasil", f"{passed}/{len(results)}")
for name, ok in results:
    st.write(("BERHASIL — " if ok else "GAGAL — ") + name)
