# Project Plan

## Milestones

Each milestone requires working code, automated tests, documentation, security checks,
acceptance criteria and a demonstration.

| # | Milestone | Acceptance criteria (summary) | Status |
|---|---|---|---|
| M1 | Feasibility, provider research, architecture, costs | Docs approved by the investor | **Done** (approved 2026-11-29) |
| M2 | Local environment + database (laptop) | One-command Docker Compose start on the laptop. Services bound to localhost. Migrations applied. Backup and restore to an external drive or cloud folder tested | **Done on Linux. Windows scripts untested** |
| M3 | Market-data connectors (free sources) | Free-source adapter passes recorded-fixture tests **and** a live smoke test. Calendars for XSAU/US. Gap and freshness detection | **Mostly done**: Yahoo daily + quotes, calendars, validation, collector worker. Open: M3-04, M3-05, M3-06 |
| M4 | Analysis (technical, fundamental, quant, news) | Indicators match reference values. Agents return schema-valid observations or abstain | Not started |
| M5 | Strategy engine + agents + coordinator | Strategies S1/S2 produce candidates on historical data deterministically | Not started |
| M6 | Deterministic risk engine | 100% branch coverage on risk rules. Property tests (size never exceeds budget) | Not started |
| M7 | Backtesting + paper trading | Event-driven engine with cost models. Walk-forward reports in BACKTESTING_REPORTS.md | Not started |
| M8 | Dashboard + notifications | Telegram alerts with ack/dismiss/executed. Core dashboard pages. Mode banner | Not started |
| M9 | Live paper trading | At least 4 weeks and at least 20 trades. Daily reports. Results vs. backtest CI | Not started |
| M10 | Controlled manual real-money pilot | Investor approval. Reduced size. Reconciliation | Not started |

## Backlog

### M1 open items (blocked: need the investor or a provider)

| ID | Task | Status |
|---|---|---|
| M1-01 | ~~Cost tiers~~. Resolved: free open sources only | Done |
| M1-02 | Broker confirmed: Al Rajhi Capital | Done |
| M1-03 | Risk: 0.5% default, adjustable to a 1% ceiling. 2% daily limit | Done |
| M1-04 | Runs on the investor's laptop: Windows, 16 GB | Done |
| M1-05 | Ask Sahm Capital and Al Rajhi Capital in writing about APIs | Blocked (investor sends) |
| M1-06 | Check IBKR US-account eligibility for Saudi residents on the official page | Pending |
| M1-07 | Read SAHMK Developer Usage Terms + Commercial Usage Policy (retention after cancellation) | Pending |
| M1-08 | Find SAHMK Starter daily-history depth and delisted coverage (needs a key) | Blocked (sign-up) |
| M1-09 | Find the Twelve Data Basic real-time US source | Pending |
| M1-10 | Confirm Twelve Data XSAU plan level and delay | Pending |
| M1-11 | Check SAHMK event endpoint availability by plan | Pending |
| M1-12 | Al Rajhi actual fees: need one contract note from the investor. Conservative default meanwhile | Blocked (investor) |

### M3 open items

| ID | Task | Status |
|---|---|---|
| M3-04 | Second free source for cross-checking prices (Twelve Data Basic, free key). Until then all data stays UNVERIFIED | Blocked (investor creates a free key) |
| M3-05 | Saudi calendar corrections from cross-stock agreement (past one-off holidays) | Pending |
| M3-06 | Telegram alert when the collector or provider is down (with M8 notifications) | Pending |
| M3-07 | SEC EDGAR filings and Saudi news (Argaam RSS) collectors, moved to M4 with news analysis | Moved |

### Completed

| ID | Task |
|---|---|
| M1-R1 | Provider research: SAHMK, Massive, Twelve Data, IBKR FAQ verified on official pages. FMP and Finnhub from secondary sources |
| M1-R2 | Architecture, risk policy, strategy gates and schema drafts |

## Decision log

| Date | Decision | Rationale |
|---|---|---|
| 2026-11-29 | Proposed: Tier 0 data until backtests pass | Real-time Tadawul (573.85 SAR/month incl. VAT) is about 11.5% of capital per month |
| 2026-11-29 | Proposed: Tadawul intraday disabled | Cost, plus only 90 days of intraday history on SAHMK Pro |
| 2026-11-29 | Proposed: no LIVE_AUTO mode in code | Advisory-only mandate |
| 2026-11-29 | **Investor decision: no paid data. Free open sources only** (FEASIBILITY_STUDY §8) | Zero data cost. Swing trading on delayed daily data |
| 2026-11-29 | **Investor decision: run on the personal laptop, no cloud server** (FEASIBILITY_STUDY §9) | Zero running cost. VPS possible later with the same stack |
| 2026-11-29 | **Investor decision: US stocks are the primary market**, Saudi secondary | US data is free and deep (Yahoo, SEC EDGAR, free keys). US session runs 17:30–00:00 Riyadh time in winter, 16:30–23:00 in summer |
