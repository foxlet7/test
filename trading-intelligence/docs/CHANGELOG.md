# Changelog

## [0.6.1] - 2026-12-01
### Changed
- **All engine messages rewritten for a non-expert:**
  - plain labels: "Buy idea", "Keep it", "Sell part of it", "Sell it", "Worth watching";
  - "What to do" first, then "Good signs" / "Warning signs";
  - a plain-word quick check (strong / OK / weak);
  - "Sell if it falls below X, which would mean this idea was wrong" instead of "thesis invalidation";
  - "how reliable is this" in words;
  - your shares, purchase price and current gain shown for holdings.
  A test fails if jargon appears (thesis, volatility, regime, 200-day, correlation, exposure, confidence).
- Affordability: a stock whose single share costs more than the maximum position for your account
  becomes "Worth watching" instead of a buy idea. US validation re-run: +8.4%/yr (was +5.7%),
  still below SPY's +10.7%/yr. The score is still not validated as predictive.
- Reliability says "Medium" (not "Low") when data is complete but the model is unproven.

## [0.6.0] - 2026-12-01
### Added
- **Investment engine intel-1** (`app/intel`), replacing the S2 breakout scan.
  - Six-dimension score: market and sector 15%, business and value 20%, price structure 20%,
    volume participation 15%, catalysts 15%, risk 15%.
  - Decisions: STRONG BUY, BUY, WATCH, HOLD, REDUCE, SELL, AVOID, NO TRADE.
  - Entry zone, thesis invalidation level (at least 2 ATR away), horizon, portfolio-aware
    sizing, sector/correlation/"better than what you hold" checks.
  - Daily brief per market, separate messages only for actionable changes (max 3 new ideas a
    day), and an append-only decision journal.
  - Telegram: /brief, /analyze SYMBOL, /cash, /performance.
- SEC EDGAR integration: point-in-time financial facts, 8-K events, sector codes, refreshed daily.
- US universe expanded to ~320 large companies plus 17 ETFs. Walk-forward validation
  (`python -m app.intel.backtest`) with score-predictiveness tests and calibration.json.
- Risk policy v0.2: investment-mode sizing (20–25% per idea, max 3% portfolio loss if
  invalidated, max 5 holdings, max 50% per sector).
### Results (honest)
- US: +5.7%/yr vs SPY +10.7%/yr (old engine −9.5%/yr). Saudi: +7.5%/yr vs equal-weight +9.0%/yr.
- The score is not validated as predictive in either market (see BACKTESTING_REPORTS.md).
### Changed
- The S2 breakout scan is retired. Its open practice positions are still managed until closed.
- Notifier memory limit 1.5 GB (the engine analyses ~340 stocks).

## [0.5.0] - 2026-12-01
### Added
- **Recommendation engine** (`app/signals`): after each Saudi close (+60 min) it scans with the
  slow-trend rule S2, the only rule that passed the 10-year test after fees. It sends BUY ideas
  with an entry limit, stop-loss, share count, money needed and maximum loss, or a "no trade
  today" message listing the stocks closest to a BUY. One scan per session. Never from stale data.
- **Hard risk engine** (`app/signals/risk.py`): loss at the stop including both fees ≤ risk
  budget (default 0.5%, ceiling 1%). Max 2 positions, max 50% of the account per position,
  cash check, and rejection when fees would eat the expected gain.
- **Practice account**: every recommendation is tracked like the backtest. Fill at the next
  open if within the limit (else expired), trailing stop raised and announced, SELL message on
  exit. /ideas shows all ideas and results.
- **Protective SELL alerts for your own holdings**: trailing stop (highest close since you
  recorded it − 3 × ATR), shown in /positions and alerted when broken (unless you set your own /stop).
- US recommendations are **off**: on the real 881 USD account the US slow rule lost money at
  every risk level from 0.5% to 3% (2.07 USD minimum fee per order).
### Fixed
- Stop/target creation time uses the application clock (consistent with price timestamps).

## [0.4.0] - 2026-11-29
### Added
- Record your own trades from Telegram: /bought, /sold (with optional fee), /undo (kept as a
  ledger correction), /positions. No selling more than you hold.
- Watching your holdings: /stop and /target levels checked against prices while the market is
  open, one alert each. A one-time alert for a ±5% daily move. A holdings summary after each
  market close with open and realized profit/loss in SAR.
- Stocks you report are verified and added automatically, and their price history is
  downloaded straight away.
- "Your holdings" table on the status page. Bot command menu in Telegram.
- Migration 0004 (position levels).
### Not included
- BUY/SELL **ideas** from the system. Those need a trading rule that passes the 10-year test
  first (next milestone).

## [0.3.0] - 2026-11-29
### Added
- Telegram: private bot (notifier container), one-time QR pairing from the status page,
  `/status` command, test message, disconnect. Alerts when the system comes back online (with
  how long it was off), when the price collector stops or recovers, and when the price source
  goes down or recovers. Each alert is sent once (deduplicated) and retried on failure.
- Plain-language status page at http://127.0.0.1:8000 (system, markets, data, latest prices, Telegram).
- Migration 0003: notification bodies and retries, telegram_link.
### Changed
- Collector: one failing symbol never blocks the others. Heartbeat during long jobs.

## [0.2.0] - 2026-11-29
### Added
- Milestone 3: free market-data collection.
  - Yahoo adapter (daily history, quotes) with rate limiting, retries, Retry-After and backoff.
  - US (XNYS) and Saudi (XSAU) trading calendars, verified against 2026 announcements.
  - Validation: no unfinished bars, OHLC sanity, Saudi ±10% limit, zero-volume placeholders,
    duplicates, calendar gaps.
  - Collector worker container: verifies the universe, catches up after the laptop was off,
    daily updates after each close, 5-minute quotes while a market is open, heartbeat.
  - Migration 0002: NYSE Arca, security metadata, append-only data-quality events.
  - API: /api/markets/status, /api/securities, /api/securities/{mic}/{symbol}/daily, /api/data/health.
- Default universe: 40 US stocks + SPY/QQQ benchmarks, 20 Saudi stocks (all verified live).
### Fixed
- start.bat left an empty database password in .env.

## [0.1.0] - 2026-11-29
### Added
- Milestone 2: local Docker stack (TimescaleDB, Redis, FastAPI) bound to 127.0.0.1.
- Initial database schema migration: reference data, market-data hypertables, signals, risk
  events, ledger, audit. Append-only triggers on 10 tables. BUY-signal and OHLC sanity
  constraints.
- Operating modes with safe transitions (no automatic-execution mode). Decimal money type.
- `/health` and mode API.
- Windows scripts: start, stop, backup, restore, test.
- 26 automated tests (unit + integration on an isolated test database).
### Decisions
- Free open data sources only. Runs on the investor's Windows laptop. Al Rajhi Capital as
  broker. US is the primary market.

## [0.0.1] - 2026-11-29
### Added
- Milestone 1 drafts: feasibility study, data-provider and broker research, architecture,
  risk policy v0.1, strategy validation gates, database schema draft, security policy, project plan.
- Placeholders for API docs, backtesting reports, deployment guide and testing report.
### Notes
- No production code. No integrations tested. No performance results exist.
