# Changelog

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
