# Trading Early Warning System (TEWS) v1.0.0

TEWS is a **read-only** Streamlit dashboard for monitoring OKX USDT-margined perpetual markets and selected global macro proxies. It combines the original 1-hour monitor with a Daily/Weekly market-regime filter. It does not place orders or access exchange accounts.

## Included in this version

- Crypto watchlist: BTC, ETH, SOL, and BNB USDT perpetual swaps from the OKX public API.
- H1 monitoring: closed OHLCV candles, EMA20/EMA50, RSI14, ATR14/ATR%, quote-volume ratio, Funding Rate, and current Open Interest.
- Multi-timeframe regime: Daily and Weekly closed candles, EMA20/50/200, RSI14, ATR%, volume ratio, and 20-candle breakout/breakdown checks.
- Decision filter: Weekly defines the main trend; Daily confirms direction; high H1/Daily risk or invalid/stale data blocks a setup and returns `WAIT`.
- Macro snapshots: Gold futures (`GC=F`), EUR/USD (`EURUSD=X`), DXY proxy (`DX-Y.NYB`), VIX (`^VIX`), and WTI (`CL=F`) from Yahoo Finance.
- Data-age checks, manual refresh, automatic refresh, H1 charts, and optional user-triggered Telegram notifications.
- WITA display timezone (`Asia/Makassar`).

## Data and interpretation limits

- OKX candles are requested as `1H`, `1Dutc`, and `1Wutc`. Only candles whose OKX `confirm` field is `1` are used.
- Daily/Weekly regime needs at least 210 closed candles for EMA200. If history is missing or stale, TEWS blocks the setup rather than inventing a regime.
- `EXPANSION` and `CONTRACTION` are rule-based trend labels. Accumulation/distribution are explicitly shown as **candidates**, not confirmed institutional activity.
- `BUY_SETUP` and `SELL_SETUP` mean that Weekly and Daily structure agree and the H1/Daily risk gates pass. They are watch conditions only—not entry instructions, a calibrated probability, or a tested strategy.
- ATR risk thresholds are starting heuristics and have not been calibrated with a per-asset backtest.
- Gold is a futures proxy, not spot XAU/USD. DXY is a Yahoo Finance proxy. Yahoo Finance data can be delayed and is not a guaranteed real-time institutional feed.
- Current Funding Rate and Open Interest are snapshots. Historical OI, CVD, liquidation heatmaps, order-book imbalance, ETF flows, on-chain metrics, an economic calendar, persistent signal history, backtesting, entry/SL/TP planning, and position sizing are not included.
- No private exchange API, account balance, order endpoint, or automatic execution is used.

## Run locally

Use Python 3.11 or 3.12, then:

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\\Scripts\\activate
pip install -r requirements.txt
cp .env.example .env               # optional, only for Telegram/environment settings
streamlit run app.py
```

For local Streamlit secrets, create `.streamlit/secrets.toml` (this file is git-ignored):

```toml
TELEGRAM_BOT_TOKEN = ""
TELEGRAM_CHAT_ID = ""
```

## Deploy/update on Streamlit Community Cloud

1. Push the project files to the GitHub repository.
2. In Streamlit Community Cloud, open the existing app settings and confirm the entrypoint remains `app.py`.
3. Under **Settings → Secrets**, add the optional Telegram values in TOML format. Do not put secrets in GitHub.
4. Save and allow the app to redeploy. Check the Cloud logs if dependency installation or startup fails.
5. Open the app and confirm H1, Daily, Weekly, and Macro data statuses before using any setup label.

## Telegram

Telegram is optional and manual. The dashboard sends a message only when the user presses **Kirim ringkasan ke Telegram**. Configure `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` as environment variables or Streamlit Secrets. Never commit actual tokens.

## Tests

Run the automated local checks:

```bash
pip install pytest
pytest -q
```

The tests validate indicator calculations, OHLCV parsing, open-candle removal, stale-data blocking, EMA200 history requirements, and Daily/Weekly setup gating. They use synthetic data and mocked API responses; they do **not** prove that external APIs or the deployed Streamlit app are currently reachable.

## Repository layout

```text
app.py                 Streamlit dashboard
tews/providers.py      OKX and Yahoo Finance adapters
tews/analysis.py       H1 indicators and transparent monitor score
tews/regime.py         Daily/Weekly regime and setup filter
tews/alerts.py         Manual Telegram notification
requirements.txt       Runtime dependencies
.env.example           Safe environment-variable template
tests/                 Automated unit tests
test_bybit.py          Standalone OKX endpoint diagnostic (legacy filename)
```
