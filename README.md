# Trading Early Warning System (TEWS) v0.2

A read-only Streamlit starter for a 1-hour multi-market monitoring dashboard covering Binance USDT perpetual crypto and macro proxies for gold, EUR/USD, DXY, VIX and WTI.

## Features
- Binance USD-M public OHLCV, funding-rate and open-interest endpoints via CCXT.
- EMA20/EMA50, RSI14, ATR14, volume ratio and 1-hour return.
- Basic transparent bullish/bearish/neutral watch classification and volatility risk flag.
- Macro proxy snapshots via Yahoo Finance (`yfinance`).
- Data-age checks and explicit `STALE DATA` / `DATA UNAVAILABLE` states.
- Automatic refresh polling (30–300 seconds, configurable).
- Macro data cached for 15 minutes to reduce unnecessary requests.
- Optional Telegram alerts.
- No exchange API keys, account permissions, order endpoints or trading execution.

## Run locally (Linux, macOS, Windows, Termux with Python support)

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\\Scripts\\activate
pip install -r requirements.txt
cp .env.example .env
streamlit run app.py --server.address 0.0.0.0
```

Open the local Streamlit URL shown in the terminal. On Android, use a Python environment that can install the dependencies; some packages may require wheels compatible with the device.

## Data source caveats
- Binance public futures endpoints are used for crypto derivatives metrics. API availability, rate limits and symbol support may change.
- Yahoo Finance is used for macro proxies. It is not a guaranteed real-time institutional feed; timestamps and availability can vary. `GC=F` is a gold futures proxy, not spot XAU/USD. `DX-Y.NYB` is a DXY proxy.
- Economic calendar, FRED official macro series, verified news ingestion, liquidation feeds, CVD and persistent background scheduling are not included in v0.1.

## Telegram (optional)
Create a Telegram bot and set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` in `.env`. Alerts are sent only when the user presses the Telegram button in the dashboard. No secrets are required for market-data collection.

## Risk model
The current score is a simple heuristic:
- +2 if close > EMA20 > EMA50; -2 if close < EMA20 < EMA50.
- +1 if RSI >= 60; -1 if RSI <= 40.
- Volatility risk is HIGH when ATR/close >= 2%, or the latest 1h return magnitude >= 2.5%.
- Funding-rate extremes are displayed as crowding warnings, not directional trade signals.

This is not a backtested strategy or a calibrated probability model. Do not use it as an automated entry/exit system.


## Deploy as a website
1. Upload this project folder to a GitHub repository.
2. In Streamlit Community Cloud, create a new app and select the repository and `app.py`.
3. Deploy. Open the generated HTTPS URL on your phone browser.
4. Keep the app open for browser-session auto-refresh.

For a persistent 24/7 alert service, deploy a separate worker process on an always-on host; a browser dashboard alone cannot guarantee alerts while closed.
