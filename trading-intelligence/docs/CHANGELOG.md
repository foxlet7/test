# Changelog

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
