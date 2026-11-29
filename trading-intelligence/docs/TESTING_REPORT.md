# Testing Report

## Milestone 2: 2026-11-29

Environment: Linux build server, Docker 29.9.3, images `timescale/timescaledb:2.17.2-pg16`,
`redis:7.4-alpine` and `python:3.12-slim`. Tests run inside the `api` container against the real
running stack.

**Result: 26 passed, 0 failed, 0 skipped.**

| Area | Tests | What they prove |
|---|---|---|
| Modes | 10 | No automatic-execution mode exists. Unknown modes are rejected. ADVISORY is reachable only from PAPER |
| Money | 7 | Decimal only (float refused). No cross-currency arithmetic. USD→SAR peg conversion |
| Config | 3 | Safe defaults (PAPER, 5,000 SAR, US primary). Invalid mode or market rejected |
| Database | 5 | Hypertables created. Reference data seeded (XNAS, XNYS, XSAU, Al Rajhi accounts). Ledger and audit log refuse UPDATE, DELETE and TRUNCATE. An incomplete BUY signal (no stop, target or expiry) is rejected by the database. Invalid OHLC candles are rejected |
| API | 1 | `/health` reports database, TimescaleDB, Redis and mode. Mode API refuses `LIVE_AUTO` and illegal transitions |

**Isolation:** integration tests create and then drop a throwaway `trading_test` database. After a
full test run the real database contained 0 ledger rows and 0 audit rows (checked).

**Manual checks:**

- `backup` → drop database → `restore` round trip: data restored, 3 hypertables present, `/health` OK.
- An `UPDATE` on `ledger_events` after the restore was still refused.

**Not yet tested:** the Windows `.bat` scripts on Windows (see DEPLOYMENT_GUIDE).
