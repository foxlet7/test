# Database Schema (draft)

PostgreSQL 16 + TimescaleDB. All timestamps are `timestamptz` in UTC. Money is `numeric(20,6)`
with an explicit `currency char(3)`. Tables marked **(immutable)** are append-only: an
`UPDATE`/`DELETE` trigger raises an error, and corrections are new rows that reference the
original.

## Reference

| Table | Key columns |
|---|---|
| `users` | id, username, password_hash (argon2id), totp_secret_enc, created_at |
| `exchanges` | mic (XSAU/XNAS/XNYS), name, tz, currency, settlement_days, price_limit_pct |
| `market_sessions` | exchange_mic, date, session_type, opens_at, closes_at, source |
| `securities` | id, exchange_mic, symbol, name_en, name_ar, isin, sector, currency, listed_on, delisted_on |
| `corporate_actions` | security_id, type (split/dividend/rights), ex_date, ratio, amount, source, received_at |
| `currency_rates` | pair, ts, rate, source |
| `providers` | id, name, plan, is_delayed, licence_notes |

## Market data (Timescale hypertables)

| Table | Key columns |
|---|---|
| `candles` | security_id, interval, ts, o, h, l, c, v, value, adjusted bool, source, event_ts, received_ts, is_delayed, quality. **PK** (security_id, interval, ts, source, adjusted) |
| `quotes` | security_id, ts, bid, ask, bid_size, ask_size, last, source, received_ts, is_delayed, quality |
| `trades_tape` | security_id, ts, price, size, source, received_ts (where licensed) |
| `provider_health` | provider_id, ts, status, latency_ms, error_code, ws_connected |

## Research and analysis

| Table | Key columns |
|---|---|
| `news_items` | id, source, url, published_at, received_at, security_ids[], headline, credibility, is_ai_summary |
| `observations` **(immutable)** | id, agent, agent_version, security_id, ts, score, confidence, evidence jsonb, data_refs jsonb |
| `model_predictions` **(immutable)** | id, model_id, model_version, security_id, ts, horizon, prediction jsonb |
| `strategy_configs` **(immutable, versioned)** | strategy, version, market, params jsonb, status, approved_by, approved_at |

## Signals and risk

| Table | Key columns |
|---|---|
| `signals` **(immutable)** | signal_id (ULID), type, security_id, strategy, strategy_version, created_at, expires_at, price, price_ts, freshness_ms, entry_low/high, stop, t1, t2, qty, capital, max_loss, exp_net_return, rr_net, confidence, validation_ref, payload jsonb |
| `signal_events` **(immutable)** | signal_id, ts, event (published/acknowledged/dismissed/executed_manual/expired/invalidated), reason |
| `risk_events` **(immutable)** | ts, rule, severity, details, blocked_signal_id |
| `scan_outcomes` | ts, strategy, market, candidates, approved, rejected_reasons jsonb (NO TRADE audit) |

## Portfolio ledger

| Table | Key columns |
|---|---|
| `accounts` | id, broker, currency, mode (paper/real) |
| `ledger_events` **(immutable)** | id, account_id, ts, type (deposit/withdraw/fx/buy/sell/fee/dividend/correction), security_id, qty, price, amount, currency, fx_rate, ref_signal_id, ref_event_id |
| `manual_executions` **(immutable)** | id, signal_id, broker, side, qty, price, fees, executed_at, entered_at, note |
| `fees` | ledger_event_id, kind (commission/exchange/clearing/vat/fx), amount, currency |
| Views | `positions_v`, `cash_balances_v`, `pnl_daily_v` are derived from the ledger, never stored as editable state |

## Backtesting and paper trading

| Table | Key columns |
|---|---|
| `backtest_runs` | id, strategy, version, data_snapshot_hash, cost_model, period, windows jsonb, metrics jsonb, code_commit |
| `backtest_trades` | run_id, security_id, entry_ts, exit_ts, qty, entry, exit, fees, pnl, reason |
| `paper_orders` / `paper_fills` | simulated orders and partial fills, linked to signal_id |

## Operations

| Table | Key columns |
|---|---|
| `notifications` | id, signal_id, channel, dedup_key, sent_at, status, error |
| `audit_log` **(immutable)** | ts, actor, action, entity, before, after, ip |
