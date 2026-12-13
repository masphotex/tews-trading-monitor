# Changelog

## 1.0.0 — 2026-12-10

- Reconciled README and runtime code: OKX public API is the crypto source; removed unused CCXT dependency.
- Split candle retrieval from derivative snapshots so Daily/Weekly downloads do not repeatedly call Funding/OI endpoints.
- Added UTC Daily and Weekly candle support, closed-candle filtering, OHLCV validation, retry/timeout handling, and explicit data-age gates.
- Integrated EMA200-based Daily/Weekly regime analysis into the Streamlit dashboard while retaining the existing H1 monitor and chart.
- Added `WAIT` gating for insufficient/stale D/W history, invalid H1 data, and elevated risk.
- Clarified accumulation/distribution as candidates rather than confirmed institutional activity.
- Added Streamlit Secrets support for manual Telegram notifications, safe `.env` template, `.gitignore`, updated diagnostics, and unit tests.
- No order placement, account access, backtest engine, or execution sizing was introduced.
