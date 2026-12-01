# Testing Report

## Investment engine intel-1: 2026-12-01

**Automated: 101 passed.** New tests cover:
- decision rules: no buying a broken trend; WAIT when the price is stretched; bearish market →
  WATCH; "cheap for a reason" flagged; a correction is HOLD and a broken thesis is SELL;
  concentration → REDUCE; a full portfolio needs a clearly better idea; sector cap; loss if
  invalidated capped at 3%;
- percentile direction;
- point-in-time, period-matched fundamentals;
- the engine end to end: one run per session, journal append-only, brief and SELL messages,
  /analyze, invalidation at least 2 ATR away.

Bugs found and fixed during validation:
- profit and revenue from different fiscal years were being paired (Mastercard);
- holdings were valued at zero on days without a valid price (false −81% drawdown);
- the invalidation level was too tight (−0.7% for Aramco, below normal noise).

Live dry run (Saudi, close of 30 Nov 2026): market bearish (26/100), so the best stock (2222,
score 78) was WATCH, not BUY. No forced trades.

## Recommendation engine: 2026-12-01

**Automated: 85 passed.**

Tests cover:
- risk sizing: loss at the stop including fees within budget, max positions, the 1% ceiling,
  US minimum fee rejected, cash, stop below entry;
- the full recommendation flow on synthetic Saudi data: BUY published once per session;
  practice fill at the next open; stop raised as the price rises; SELL on the stop;
- "no trade" message naming the closest stocks;
- stale data never producing a recommendation.

**Real run (Saudi close, Mon 30 Nov 2026):** 20 stocks checked, 1 in an uptrend, 0 at a new high,
so **no trade**. US slow rule on the real 881.51 USD account (2.07 USD per order), 10 years:
−46% / −42% / −53% / −44% at 0.5% / 1% / 2% / 3% risk, so US BUY ideas stay off.

## Holdings and alerts: 2026-11-29

**Automated: 70 passed.** `tests/integration/test_positions_flow.py` simulates the Monday
30 Nov 2026 US session with four holdings (example quantities and intraday prices; Friday
closes are real):
- trades are recorded, and selling more than you hold is refused;
- stop-loss and target are set;
- a +5% move alerts once;
- the stop-loss alert fires once;
- the sale is recorded;
- exactly one after-close summary is sent, with open P/L and realized P/L (checked by hand).

## Telegram + status page: 2026-11-29

**Automated: 69 passed, 0 failed.**

Telegram tests use a fake Telegram server. They cover:
- pairing refused with a wrong code;
- nothing answered before pairing;
- strangers ignored after pairing;
- updates never processed twice;
- duplicate alerts suppressed;
- failed sends retried;
- health alerts sent once per transition (down, then recovered);
- "back online" message stating the downtime;
- the token never appearing in error messages, with URL logging silenced.

Manual checks:
- without a token the notifier waits and the page shows setup steps;
- after adding a token and restarting, the containers pick it up;
- the token does not appear in container logs;
- the QR connect box renders.

**Not tested:** a real Telegram account, because no token exists in the build environment. The
first real test is the investor's own setup.

## Milestone 3 (price collectors): 2026-11-29

**Automated: 54 passed, 0 failed** (unit + integration), plus **2 live tests passed** against the
real provider (`pytest -m live`).

| Area | What is proven |
|---|---|
| Calendars | Saudi Eid al-Fitr 2026 and National Day 2026 match the exchange's announcements. Sun–Thu week, 10:00–15:00 Riyadh. US Thanksgiving closure and 13:00 early close. US hours shown as 17:30–00:00 Riyadh in winter |
| Unfinished bars | Today's bar is **never stored** until 30 minutes after the session closes (tested with a real response recorded mid-session) |
| Provider handling | 429 with Retry-After honoured. Exponential backoff on 5xx. Gives up after 4 retries. 404 not retried. Error payloads rejected |
| Validation | Inconsistent OHLC dropped. Saudi moves beyond the ±10% limit flagged. Split days exempt. Duplicates, zero volume and calendar gaps reported |
| Collector (integration) | Universe verification. Idempotent daily backfill. Corporate actions stored. Quotes polled only while a market is open. Provider outage recorded as DOWN |

**Live end-to-end run (real provider, 2026-11-29 11:51 UTC):**

| Step | Result |
|---|---|
| Verify universe | 62 / 62 symbols confirmed (name, exchange, currency) |
| US daily history (10 years) | 42 symbols, 105,588 bars, **0 data-quality warnings** |
| Saudi daily history (10 years) | 20 symbols, 46,160 bars, 1,819 warnings (below) |
| Saudi live quotes | 20 / 20 |
| Duration | 1 min 57 s |

**What the Saudi warnings showed (real findings about the free data):**

1. **Placeholder rows:** 1,563 bars with zero volume and open = high = low = close on normal
   trading days (e.g. Aramco on Thu 25 Sep 2025). That is about 2.8% of recent Saudi bars.
   They are kept, marked SUSPECT, and must be excluded by every strategy.
2. **Calendar library gaps, not data gaps:** the same dates are "missing" or "unexpected" for
   *every* Saudi stock: one-off holidays such as 23 Nov 2022 (World Cup holiday) and Eid dates in
   2021–2025 that the calendar library has slightly wrong. The 2026 calendar was verified
   correct. Backlog M3-05 adds a correction based on agreement across stocks.
3. **Empty row from the provider:** Sun 15 Nov 2026 came back empty for 2222 and was reported as
   a gap.
4. 10 large one-day moves beyond the ±10% Saudi limit were flagged SUSPECT.
5. Saudi bars before 2021 can't be checked against trading days (the calendar starts in 2021)
   and are labelled PRE_CALENDAR.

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
