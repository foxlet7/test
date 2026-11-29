# Data Provider Comparison

Researched 2026-11-29. Legend: **[V]** read on the official page that day, **[S]** search snippet
of an official page, **[3P]** third-party source, **[M]** prior knowledge, **[?]** unknown.
**No provider has been integration-tested yet.** Re-check every price on the live page before
paying.

## 1. Saudi market (Tadawul)

### 1.1 Saudi Exchange (official)

- Offers Best Price, Market Depth (5 levels) and a full Market Data Feed, real-time or delayed,
  plus historical data [S]. Source: https://www.saudiexchange.sa/wps/portal/saudiexchange/trading/market-services/market-information-services/market-data
- Direct licences are aimed at information vendors. Annual distribution licences are quoted in
  the tens to hundreds of thousands of SAR [S, versions conflict]. Fees: https://www.saudiexchange.sa/wps/portal/saudiexchange/rules-guidance/fees
- **Verdict:** not suitable for a personal account. Use a licensed vendor.

### 1.2 SAHMK, primary candidate

Sources [V]: https://www.sahmk.sa/en/developers/pricing · https://www.sahmk.sa/en/developers/docs/rate-limits · Python SDK https://github.com/sahmk-sa/sahmk-python

- States that it is a **licensed information provider of the Saudi Exchange** and is listed in
  the exchange's providers directory [V].
- **Prices are in SAR and exclude 15% VAT** [V].

| Plan | SAR / month (ex VAT) | Incl. VAT | Prices | History | Requests | WebSocket |
|---|---|---|---|---|---|---|
| Free | 0 | 0 | 15-min delayed | **None** | 100/day, 10/min, 1 key | No |
| Starter | 149 | 171.35 | 15-min delayed | Daily/weekly/monthly OHLCV. Financials up to 3 years | 5,000/day, 100/min, 3 keys | No |
| Pro | 499 | 573.85 | **Real-time** | + 15/30/60-min, **90 days** each | 50,000/day, 500/min, 10 keys | Yes (quote, trade, depth channels) |
| Business | 1,499 | 1,723.85 | Real-time | + 5-min (90 days). 15/30-min 6 months. 60-min 1 year | 150,000/day, 1,000/min, 30 keys | Yes, premium on request |
| Enterprise | Contract | — | — | 1-min where enabled | Custom | Yes |

Other facts [V]:

- The yearly plan saves "up to 20%".
- There is no trial for paid plans.
- HTTP 429 `RATE_LIMITED` responses come with `Retry-After`. Daily quotas reset at midnight Asia/Riyadh.
- Market depth is **not enabled automatically**. It needs a separate request on Pro+: top-5 levels, or top-20 on Premium.
- Real-time products also need an activation request.
- Quotes carry `is_delayed`, and an `auction` object during live auctions.
- Batch quotes take up to 50 symbols.
- An event endpoint covers FINANCIAL_REPORT, DIVIDEND_ANNOUNCEMENT and STOCK_SPLIT, with AI-generated summaries. The plan tier for it is not confirmed [?].

Licensing (pricing-page FAQ) [V]:

- Derived analytics, indicators and backtesting are permitted.
- Internal storage and caching are permitted for calculations, analysis and testing.
- Redistribution of raw data needs a separate agreement.
- Displayed data must be credited "data provided by SAHMK".
- Real-time display may need separate authorisation.
- **Open:** the full Developer Usage Terms have not been read, including retention of stored data after a plan is cancelled [?].

**Verdict:** the best fit. Starter for swing trading. Pro and above only if intraday is justified.

### 1.3 Twelve Data (Tadawul)

- Tadawul (`XSAU`) is in Twelve Data's exchange catalogue: `GET /exchanges?code=XSAU` returned
  "Saudi Exchange / Tadawul / Asia/Riyadh" [V].
- The plan level needed is Pro (Level B), per a support article in search results [S]. The
  article URL now returns "page doesn't exist" [V]. Delay type is unknown [?].
- **Verdict:** a possible second source for validating Saudi data later. Not a primary source.

### 1.4 Other Saudi sources

- **ICE Consolidated Feed** and **QuantHouse (Iress)** redistribute Tadawul data [S].
  Institutional pricing. Not suitable for this account.
- **"Kun Data / StockerAPI"** (GitHub) claims a Tadawul WebSocket API [S]. Licence status
  unverified, so it is excluded until it is shown to be a licensed redistributor.

## 2. US market

### 2.1 Massive (formerly Polygon.io)

Sources [V]: https://massive.com/pricing. Rebrand notice: https://massive.com/blog/polygon-is-now-massive (dated 30 Oct 2025 [S]; `api.polygon.io` keeps working [S]).

| Plan | USD / month | Timeframe | History | Calls | WebSocket | Notes |
|---|---|---|---|---|---|---|
| Stocks Basic | 0 | End of day | 2 years | 5/min | No | Corporate actions, reference data, minute aggregates, indicators |
| Stocks Starter | 29 | 15-min delayed | 5 years | Unlimited | Aggregates (min/sec) | Snapshots, flat files |
| Stocks Developer | 79 | 15-min delayed | 10 years | Unlimited | + trades | Trades |
| Stocks Advanced | 199 | **Real-time** | 20+ years | Unlimited | + quotes, LULD | Financials & ratios included |

All plans are "Individual use only" [V]. Annual billing saves 20% [V]. Benzinga news is an add-on
at 99 USD/month [V].

**Verdict:** the best US source for historical and backtest data. Use Basic first, then Starter.

### 2.2 Twelve Data

Source [V]: https://twelvedata.com/pricing (markdown version: https://twelvedata.com/pricing.md)

| Plan | Credits / min | WS credits | USD / month (annual) | Coverage |
|---|---|---|---|---|
| Basic | 8 (800/day) | 8 trial | 0 | **Real-time US equities and ETFs**, forex, crypto. Internal non-display. Not for commercial use |
| Grow | 55 / 144 / 377 | 8 trial | 29 / 49 / 79 (24 / 41 / 66) | 20+ markets, real-time US stocks, fundamentals |
| Pro | 610 / 987 / 1,597 | 500 / 1,000 / 1,500 | 99 / 149 / 229 (82 / 124 / 191) | 70+ markets, real-time EU, add-ons |
| Ultra | 2,584+ | 2,500+ | 329+ | 80+ markets, SLA |

Individual plans are for personal or internal use [V]. Fundamentals endpoints are heavy, for
example `/income_statement` costs 100 credits per symbol [V].

**Verdict:** free real-time US quotes for a small watchlist, used as the live-quote source in Tier 0.
Consolidation method and venue are unknown [?].

### 2.3 Financial Modeling Prep

- Personal plans: Basic free, Starter 29, Premium 69, Ultimate 139 USD/month. The screener covers
  US only on Starter and "full" coverage on Ultimate [S]. The official page returned HTTP 403 to
  automated download [V].
- **Verdict:** a candidate for fundamentals (Agent D) if Massive financials are not enough.
  Saudi coverage unknown [?].

### 2.4 Finnhub

- Self-serve plans are listed as personal use. Third-party sources give conflicting prices [3P].
  The pricing page is JavaScript-rendered and was not readable [V].
- **Verdict:** deferred. Re-evaluate only if news sentiment or estimates are needed.

### 2.5 Interactive Brokers market data

- Real-time data is available to account holders through the official API, with market-data
  subscriptions [M].
- It is only usable if the investor holds an eligible IBKR account [?].

### 2.6 SEC EDGAR

- Free official filings: submissions JSON, XBRL company facts, full-text search [M].
- It needs a declared User-Agent and keeping within the fair-access request rate [M].
- **Verdict:** the primary US filings source for Agent E.

## 3. Weighted comparison (personal use, at this capital)

Scored 1–5, where 5 is best. Weights reflect what matters for daily-bar swing advisory.

| Criterion (weight) | SAHMK Starter | SAHMK Pro | Massive Basic | Massive Starter | Twelve Data Basic | Twelve Data Pro |
|---|---|---|---|---|---|---|
| Market fit (25) | 5 Saudi | 5 Saudi | 4 US | 5 US | 3 US | 3 both [?] |
| Cost at 5k SAR (25) | 3 | 1 | 5 | 4 | 5 | 2 |
| History for backtests (20) | 3 [?] | 3 | 2 | 4 | 2 | 3 |
| Freshness (10) | 2 delayed | 5 | 1 EOD | 2 delayed | 4 RT | 4 |
| Licensing clarity (10) | 4 | 4 | 4 | 4 | 4 | 4 |
| Corporate actions / fundamentals (10) | 4 | 5 | 4 | 4 | 2 | 4 |
| **Weighted score (/5)** | **3.60** | **3.50** | **3.55** | **4.05** | **3.40** | **3.05** |

**Selection for Tier 0/1:**

- Saudi: SAHMK (Free, then Starter).
- US history: Massive (Basic, then Starter).
- US live quotes: Twelve Data Basic.
- US filings: SEC EDGAR.

## 4. Data-integration rules

1. Every record stores `source`, `exchange`, `symbol`, `currency`, `event_ts`, `received_ts`,
   `freshness_ms`, `is_delayed` and `quality`.
2. Prices from different providers are **never mixed in one series**. A second provider is used
   only for reconciliation checks: the absolute close difference must stay within tolerance
   before failover is allowed.
3. Adjusted and unadjusted series are stored separately, with the corporate-action ledger that
   links them.
4. Failover is allowed only to a provider that has been independently validated for that market
   and the same `is_delayed` class.

## 5. Open verification tasks

- M1-07: Read the SAHMK Developer Usage Terms and Commercial Usage Policy (retention, personal use).
- M1-08: Find out how far back SAHMK Starter daily history goes, and whether it includes delisted symbols.
- M1-09: Find out the Twelve Data Basic US real-time source (venue or consolidated).
- M1-10: Confirm Twelve Data XSAU plan level and delay type.
- M1-11: Find out whether the SAHMK event/announcement endpoint is available on Starter.
