# Architecture

Status: DRAFT for approval · Style: **modular monolith + independent workers** on one VPS.

## 1. Guiding principles

1. **Deterministic core, explanatory AI.** Prices, indicators, signals, position sizes and risk
   limits are computed by deterministic, unit-tested code. An LLM may summarise news and explain
   a signal. It never produces numbers that reach a decision.
2. **The risk engine has the last word.** It is a pure function with no network or LLM access.
   Any agent output that conflicts with it is discarded and logged.
3. **Freshness is a first-class field.** No BUY signal is published from data outside the
   strategy's freshness tolerance.
4. **Immutability.** Signals, executions and ledger entries are append-only. Corrections are new
   events that reference the original.
5. **Mode safety.** The operating mode is DEVELOPMENT, BACKTEST, PAPER or ADVISORY. There is **no
   LIVE_AUTO mode in the code.**
6. **Interfaces before vendors.** Every provider sits behind a port, so SAHMK, Massive and Twelve
   Data are adapters that can be swapped.

## 2. Component view

```
                ┌─────────────────────────── VPS (Docker Compose) ───────────────────────────┐
 Providers      │                                                                             │
 SAHMK ────────►│  ingest-worker (asyncio)        ┌──────────────┐     api (FastAPI)         │◄── HTTPS ── Browser (Next.js)
 Massive ──────►│   ├ REST pollers / backfill ───►│ PostgreSQL + │◄──► ├ REST + WS to UI      │
 TwelveData ───►│   ├ WebSocket clients            │ TimescaleDB  │     ├ auth (single user)   │
 SEC EDGAR ────►│   └ validation + dedup           └──────▲───────┘     └ ledger / reconcile   │
                │            │ events                     │                                    │
                │            ▼                            │                                    │
                │        ┌───────┐  tasks   analysis-worker (Celery)                          │
                │        │ Redis │────────► ├ agents A–G (pure functions over data)           │
                │        └───┬───┘          ├ strategy engine → candidates                    │
                │            │              ├ coordinator → risk engine → signal              │
                │            │              └ paper-trading simulator                         │
                │            ▼                                                                 │
                │     notify-worker ──► Telegram Bot API / Web Push / email                    │
                │     scheduler (Celery beat): calendars, session state, EOD jobs, reports    │
                │     Caddy (TLS, reverse proxy) · backups · healthchecks                     │
                └─────────────────────────────────────────────────────────────────────────────┘
```

Only Caddy listens publicly, on ports 443 and 80 (redirect). Postgres, Redis and the workers sit
on an internal Docker network.

## 3. Code layout (planned)

```
trading-intelligence/
  backend/
    app/
      core/          config, modes, clock, money (Decimal), calendars
      domain/        pure models: Security, Bar, Quote, Signal, Position, LedgerEvent
      ports/         MarketDataPort, FundamentalsPort, NewsPort, BrokerPort, NotifierPort
      adapters/      sahmk/, massive/, twelvedata/, edgar/, telegram/, manual_broker/
      ingest/        backfill, streaming, validation, dedup, gap detection
      analytics/     indicators (TA-Lib + verified pure-numpy fallbacks), regime, stats
      agents/        technical, quant, liquidity, fundamental, news, regime, validation
      strategies/    swing/, momentum/, intraday/ (each with params + versioned config)
      signals/       coordinator, signal state machine, expiry
      risk/          sizing, limits, circuit breaker (no I/O)
      portfolio/     ledger, FX, cash/settlement, P&L, reconciliation
      backtest/      event-driven engine, cost models, walk-forward; vectorbt for research
      paper/         live simulator reusing backtest fill models
      api/           FastAPI routers
      workers/       celery app, schedules
    tests/           unit, property-based, integration (recorded fixtures), backtest golden tests
  frontend/          Next.js + TS + Tailwind + shadcn/ui
  deploy/            docker-compose.yml, Caddyfile, backup scripts
  docs/
```

## 4. Signal pipeline (deterministic)

```
bars/quotes ─► Data-quality gate ─► Strategy rules ─► Candidate
                (fresh? complete?     (entry, stop,      │
                 delayed allowed?)     targets, expiry)  ▼
                                         Agents A–G produce scored Observations
                                                         │
                                                         ▼
                                     Coordinator: merges scores, flags conflicts,
                                     applies regime filter, Agent G veto → NO TRADE
                                                         │
                                                         ▼
                                     Risk engine (hard): size, fees, exposure,
                                     daily-loss breaker, net R:R ≥ min → APPROVE / REJECT
                                                         │
                                       APPROVE ─► Signal (immutable, unique ID) ─► Notifier
                                       REJECT  ─► logged with reason (visible in dashboard)
```

- **Signal states:** `WATCHLIST → BUY → (EXECUTED_MANUAL | EXPIRED | INVALIDATED)`. Then
  `HOLD → PARTIAL_SELL / SELL`. `NO TRADE` is recorded as an explicit outcome per scan.
- **Agent outputs** follow one schema:
  `{agent, version, symbol, ts, score ∈ [-1,1], confidence ∈ [0,1], evidence[], data_refs[]}`.
  An agent that lacks data returns `abstain`, never a guess.
- **LLM use** is limited to Agent E (news classification, with source and timestamp required) and
  the coordinator's *narrative*. The narrative is generated after the decision, from the
  structured payload. A validator rejects any number in the text that is not in the payload.

## 5. Unified market and portfolio model

- `Exchange` (XSAU, XNAS, XNYS) holds its calendar, sessions, tick rules, price limits, settlement
  lag and currency.
- Money uses `Decimal` with an explicit currency. FX conversions are ledger events with a rate,
  source, timestamp and cost.
- The portfolio is reported in SAR. Each position keeps its native currency and its cost basis.
- Session states: `PRE`, `OPEN_AUCTION`, `CONTINUOUS`, `CLOSE_AUCTION`, `POST`, `AFTER_HOURS`, `CLOSED`, `HOLIDAY`.

## 6. Reliability

- **WebSocket clients:** heartbeat, reconnect with jittered exponential backoff, resubscribe, and
  gap backfill through REST after reconnecting.
- **Rate limiter:** a token bucket per provider and key, configured from the documented limits.
  It honours `Retry-After`.
- **Deduplication:** key `(source, symbol, interval, event_ts)`, with idempotent upserts.
- **Gap detection:** expected bars from the exchange calendar, compared with received bars. Gaps
  raise a data-quality event.
- **Health:** each worker writes a heartbeat. The `/health` endpoint aggregates them. An external
  uptime monitor pings it, and the notifier alerts when any heartbeat goes stale.

## 7. Technology decisions (ADR summary)

| # | Decision | Reason | Alternatives rejected |
|---|---|---|---|
| ADR-1 | Modular monolith + Celery workers | One person to operate, one VPS | Microservices (operational cost) |
| ADR-2 | PostgreSQL 16 + TimescaleDB | Relational ledger plus time-series hypertables in one database | Separate time-series DB (more moving parts) |
| ADR-3 | Redis (broker, cache, dedup sets) | Celery standard | RabbitMQ (extra service) |
| ADR-4 | Own event-driven backtester as the source of truth. vectorbt for fast research only | Same fill and cost models as paper trading. Avoids optimistic vectorised fills | vectorbt-only |
| ADR-5 | Caddy reverse proxy | Automatic TLS, simple config | nginx + certbot |
| ADR-6 | Telegram first | Free, instant, inline buttons for acknowledge/dismiss/executed | SMS (cost) |
| ADR-7 | No ML model in production until a baseline rule strategy is validated | Avoid unvalidated complexity | Start with XGBoost/PyTorch |
