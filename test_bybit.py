import streamlit as st
import requests

st.title("TEWS - OKX API Connection Test")

url = "https://www.okx.com/api/v5/market/ticker"

try:
    response = requests.get(
        url,
        params={"instId": "BTC-USDT-SWAP"},
        timeout=15
    )

    st.write("HTTP Status:", response.status_code)
    data = response.json()
    st.json(data)

    if response.status_code == 200 and data.get("code") == "0":
        st.success("BERHASIL: Streamlit Cloud dapat mengakses OKX.")
    else:
        st.error("GAGAL: OKX mengembalikan respons error.")

except Exception as e:
    st.error(f"Koneksi gagal: {e}")
