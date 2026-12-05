
import streamlit as st
import requests

st.set_page_config(page_title="TEWS - OKX API Test", layout="wide")
st.title("TEWS - OKX Perpetual API Diagnostic")

BASE_URL = "https://www.okx.com"
INST_ID = "BTC-USDT-SWAP"

tests = [
    {
        "name": "1. Ticker / Harga BTC",
        "path": "/api/v5/market/ticker",
        "params": {"instId": INST_ID},
    },
    {
        "name": "2. Open Interest (OI)",
        "path": "/api/v5/public/open-interest",
        "params": {"instType": "SWAP", "instId": INST_ID},
    },
    {
        "name": "3. Funding Rate",
        "path": "/api/v5/public/funding-rate",
        "params": {"instId": INST_ID},
    },
    {
        "name": "4. Candlestick 1 Jam (OHLCV)",
        "path": "/api/v5/market/candles",
        "params": {"instId": INST_ID, "bar": "1H", "limit": "5"},
    },
]

session = requests.Session()
session.headers.update({"User-Agent": "TEWS-OKX-Diagnostic/1.0"})

results = []

for test in tests:
    st.divider()
    st.subheader(test["name"])

    try:
        response = session.get(
            BASE_URL + test["path"],
            params=test["params"],
            timeout=20,
        )

        st.write("HTTP Status:", response.status_code)

        try:
            data = response.json()
        except ValueError:
            st.error("Respons bukan JSON.")
            st.code(response.text[:1000])
            results.append((test["name"], False))
            continue

        api_ok = (
            response.status_code == 200
            and str(data.get("code")) == "0"
        )

        if api_ok:
            st.success("BERHASIL")
            results.append((test["name"], True))
        else:
            st.error("GAGAL - API mengembalikan error.")
            results.append((test["name"], False))

        st.json(data)

    except requests.RequestException as error:
        st.error(f"Koneksi gagal: {error}")
        results.append((test["name"], False))

st.divider()
st.subheader("Ringkasan hasil tes")

passed = sum(1 for _, ok in results if ok)
total = len(results)

st.metric("Endpoint berhasil", f"{passed}/{total}")

for name, ok in results:
    if ok:
        st.write(f"BERHASIL — {name}")
    else:
        st.write(f"GAGAL — {name}")

if passed == total:
    st.success("Semua endpoint OKX berhasil diakses dari Streamlit Cloud.")
else:
    st.warning("Ada endpoint yang belum berhasil. Periksa detail respons di atas.")
