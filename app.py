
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
    page_title="TEWS | Trading Early Warning System",
    page_icon="📡",
    layout="wide",
)

st.title("Trading Early Warning System")
st.caption("Multi-market monitor · OKX Crypto + Gold + Forex · 1H · Read-only")

st.warning(
    "Informational monitoring only. No orders are placed "
    "and no exchange trading permissions are used."
)


@st.cache_data(ttl=900, show_spinner=False)
def cached_macro():
    return fetch_macro()


with st.sidebar:
    st.header("Control Panel")

    selected = st.multiselect(
        "Crypto watchlist",
        list(WATCHLIST),
        default=list(WATCHLIST),
    )

    auto_refresh = st.toggle("Auto-refresh", value=True)

    refresh_seconds = st.select_slider(
        "Refresh interval",
        options=[30, 60, 120, 300],
        value=60,
        format_func=lambda x: f"{x} seconds",
    )

    refresh = st.button(
        "Refresh now",
        type="primary",
        use_container_width=True,
    )

    st.caption(
        "Crypto snapshots refresh automatically. "
        "Macro proxies are cached for 15 minutes. "
        "This is polling, not tick-by-tick streaming."
    )

    st.divider()
    st.subheader("Data policy")
    st.write("Crypto: OKX public SWAP market endpoints")
    st.write("Macro: Yahoo Finance chart data")
    st.write("Trading: disabled")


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
            "Market": symbol,
            "Status": result.get("status"),
            "Bias": result.get("bias", "—"),
            "Risk": result.get("risk", "—"),
            "Price": result.get("price"),
            "RSI": result.get("rsi14"),
            "ATR %": result.get("atr_pct"),
            "Funding": result.get("funding_rate"),
            "OI": result.get("open_interest"),
            "Reason": result.get(
                "reason",
                "; ".join(result.get("reasons", [])),
            ),
        })

    except Exception as exc:
        errors.append(f"{symbol}: {exc}")

        rows.append({
            "Market": symbol,
            "Status": "DATA UNAVAILABLE",
            "Bias": "—",
            "Risk": "UNKNOWN",
            "Reason": str(exc)[:150],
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
    f"Last refresh: {snap['time'].strftime('%Y-%m-%d %H:%M:%S UTC')}"
)

st.subheader("1 · Crypto market status")

if snap["rows"]:
    table = pd.DataFrame(snap["rows"])
    st.dataframe(
        table,
        use_container_width=True,
        hide_index=True,
    )
else:
    st.info("Select at least one crypto market in the sidebar.")


st.subheader("2 · Global macro monitor")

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
        "Instrument": name,
        "Latest": item.get("value"),
        "Timestamp UTC": (
            ts.strftime("%Y-%m-%d %H:%M") if ts else "—"
        ),
        "Age (hours)": (
            round(age_h, 1) if age_h is not None else None
        ),
        "Validation": "OK" if valid else "STALE / UNAVAILABLE",
    })

st.dataframe(
    pd.DataFrame(macro_rows),
    use_container_width=True,
    hide_index=True,
)

st.caption(
    "Macro symbols are market proxies, not all spot instruments. "
    "Yahoo Finance availability and timestamps can be delayed or incomplete."
)


st.subheader("3 · Technical detail")

if snap["frames"]:
    symbol = st.selectbox(
        "Select chart",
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
                name="Price",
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
                f"Volume ratio: **{latest.volume_ratio:.2f}**"
            )
        else:
            st.write(
                f"RSI(14): **{latest.rsi14:.1f}** · "
                f"ATR(14): **{latest.atr_pct:.2f}%**"
            )


st.subheader("4 · Alerts & risk controls")

alerts = []

for r in snap["rows"]:
    if r.get("Status") != "OK":
        alerts.append(
            f"{r['Market']}: {r.get('Status')} — {r.get('Reason')}"
        )

    elif r.get("Risk") == "HIGH":
        alerts.append(
            f"{r['Market']}: HIGH RISK — "
            f"{r.get('Bias')}; {r.get('Reason')}"
        )

if alerts:
    for alert in alerts:
        st.error(alert)
else:
    st.success(
        "No high-risk or invalid-data alert in the latest snapshot. "
        "This is not a trade recommendation."
    )

if st.button("Send current alerts to Telegram"):
    if alerts:
        ok, msg = send_telegram(
            "TEWS ALERT\n" + "\n".join(alerts)
        )

        if ok:
            st.success(msg)
        else:
            st.warning(msg)
    else:
        st.info("No alerts to send.")


with st.expander("5 · Validation, limitations & next development"):
    st.markdown("""
- Crypto candles are rejected as stale when the latest candle exceeds the configured age threshold.
- Crypto market data uses OKX public SWAP endpoints.
- Macro data is checked for missing values and age; Yahoo Finance is a convenience source, not an institutional real-time feed.
- Funding and open interest are best-effort fields. Missing values remain blank; they are never fabricated.
- CVD, liquidation heatmap, exchange-wide breadth, economic calendar and verified news classification are not yet implemented.
- The current score is a transparent heuristic, not a statistically validated prediction model.
- No order placement, account access, API secret, leverage or position sizing is implemented.
""")

st.caption(
    "TEWS v0.3 · OKX public data · Auto-refresh polling · "
    "Read-only · For research and risk awareness, not financial advice."
)
