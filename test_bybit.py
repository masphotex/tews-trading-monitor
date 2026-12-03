import streamlit as st
import requests

st.title("TEWS - Bybit API Connection Test")

url = "https://api.bybit.id/v5/market/tickers"

try:
    response = requests.get(
        url,
        params={"category": "linear", "symbol": "BTCUSDT"},
        timeout=15
    )

    st.write("HTTP Status:", response.status_code)

    data = response.json()
    st.json(data)

    if response.status_code == 200 and data.get("retCode") == 0:
        st.success("BERHASIL: Server Streamlit dapat mengakses Bybit.")
    else:
        st.error("GAGAL: Bybit mengembalikan respons error.")

except Exception as e:
    st.error(f"Koneksi gagal: {e}")
