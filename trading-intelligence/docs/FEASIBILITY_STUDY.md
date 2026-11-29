# Feasibility Study: Milestone 1

Date: 2026-11-29 · Status: **DRAFT, waiting for investor approval**

## 0. Verification legend

Research was done on 2026-11-29 with web searches and direct downloads of the providers'
official pages.

- **[V]** Read on the provider's official page on 2026-11-29. The URL is in DATA_PROVIDERS.md or BROKER_RESEARCH.md.
- **[S]** Seen only in a search-result snippet of an official page. Probably correct, but re-check it.
- **[3P]** Third-party source only. Unverified.
- **[M]** Prior knowledge, not checked this session. Verify it before relying on it.
- **[?]** Unknown. Answering it is a backlog task.

No integration has been tested against a live API. No API key exists yet. No performance number
in this repository has been measured, because none has been produced yet.

## 1. Executive summary

1. **The system is technically feasible.** Every component uses standard technology and
   documented provider APIs.
2. **At 5,000 SAR, data cost is the main constraint, not technology.** SAHMK, a licensed
   information provider listed by the Saudi Exchange [V], starts real-time Tadawul data and
   WebSocket at the **Pro plan: 499 SAR/month + 15% VAT = 573.85 SAR [V]**. That is about **11.5%
   of the account every month**, so a strategy would need about 138% a year of gross return just
   to pay for its data.
3. **Tadawul intraday trading is not viable at this capital.** Beyond the cost, Pro keeps only
   **90 days** of 15/30/60-minute history [V]. One year of 60-minute history needs Business, at
   **1,499 SAR + VAT [V]**. That is too little history to validate an intraday strategy
   statistically. Intraday stays in the architecture but is **disabled** for Tadawul.
4. **Swing and momentum trading on daily bars is the realistic core.** It needs only daily
   OHLCV and delayed quotes. In the Saudi market, that means **SAHMK Starter: 149 SAR + VAT =
   171.35 SAR/month**, with daily, weekly and monthly history, bulk quotes, 3 years of financials
   and 5,000 requests/day [V]. The Free plan has **no historical access** [V].
5. **US data is cheap to start.** Twelve Data Basic is free and includes real-time US equities,
   but only 8 credits/min (800/day) and internal non-display use [V]. Massive (formerly
   Polygon.io) Basic is free: end-of-day only, 2 years of history, 5 calls/min [V]. Massive
   Starter costs 29 USD/month: 15-minute delayed data and 5 years of history [V].
6. **No verified retail trading API exists for Sahm Capital or Al Rajhi Capital** (§3). That
   matches the advisory-only design. IBKR states that **"Residents or citizens of Saudi Arabia …
   are restricted from trading on the Saudi Exchange (Tadawul) with IBKR"** [V].
7. **The 10,000 SAR goal (+100%) is not a planning assumption.** With 25–50 SAR of planned risk
   per trade and data costs that can reach 7% a month, the honest base case is that the system
   **costs more than it earns** at this capital, unless a measured edge proves otherwise. The
   system's job is to find out, cheaply and truthfully.

## 2. Market-access facts that shape the design

| Topic | Finding | Status |
|---|---|---|
| Tadawul session | Sun–Thu. Opening auction 09:30–10:00, continuous trading 10:00–15:00 [S]. Closing auction 15:00–15:20 [3P]. IBKR quotes trading 10:00–15:20 AST [V] | Mixed |
| Tadawul 2026 holidays | Eid al-Fitr: closed after Mon 16 Mar, reopened Tue 24 Mar 2026. National Day: Wed 23 Sep 2026 | [S] exchange announcements |
| Tadawul fees | Exchange trading commission 0.5 bps. Broker fees are not capped by the exchange [S]. Example broker all-in 0.1306% + VAT [3P] | Confirm with your broker |
| Tadawul daily price limit | ±10% on Main Market equities | [M] |
| Tadawul settlement | T+2 | [M] |
| US session | 09:30–16:00 ET regular. Extended hours roughly 04:00–20:00 ET, depending on venue | [M] |
| US settlement | T+1 since May 2024 | [M] |
| US pattern-day-trader rule | Applies to margin accounts. A **cash account** (this project allows no margin) avoids PDT but may trade only with settled cash. FINRA reform status not checked | [M]/[?] |
| USD/SAR | Pegged at 3.75 SAR per USD. Broker FX spreads and fees apply | Peg [M], fees [?] |

**Design consequences:** the calendar engine holds two calendars, Tadawul's Sun–Thu week and US
holidays, plus short-notice Ramadan and Eid schedules. US cash accounts need settlement-aware
cash tracking. Auctions are flagged separately from continuous trading, because SAHMK returns an
`auction` object during live auctions [V].

## 3. Broker findings (detail in BROKER_RESEARCH.md)

| Broker | Official retail API | Paper trading | Notes |
|---|---|---|---|
| Sahm Capital | **None found** | None found | CMA-licensed, Saudi + US in one app [3P]. Ask cs@sahmcapital.com |
| Al Rajhi Capital | **None found** for retail | None found | Algorithmic trading offered to institutional clients [S]. The bank's open-banking portal is not brokerage [S] |
| Interactive Brokers | TWS API / Client Portal API [M] | Yes [M] | **Tadawul restricted for Saudi residents/citizens [V].** US-stock eligibility for Saudi residents unverified [?] |

Policy: no unofficial endpoints, no browser automation, no stored broker passwords.

## 4. Cost analysis

Rate: 1 USD = 3.75 SAR. SAHMK prices exclude 15% VAT [V], so VAT is added below. VAT treatment
of foreign USD services is not assessed [?].

| Item (monthly) | Tier 0: Research | Tier 1: Swing advisory | Tier 2: Intraday-capable |
|---|---|---|---|
| Saudi data | SAHMK Free: 0 (delayed quotes, fundamentals, **no history**) | SAHMK Starter **171.35** | SAHMK Pro **573.85** (Business **1,723.85** for one year of 60-min history) |
| US data | Twelve Data Basic + Massive Basic + SEC EDGAR: 0 | Massive Starter 29 USD = **108.75** (+ Twelve Data Basic, free) | Massive Advanced 199 USD = **746.25** (real-time, quotes, 20+ years) |
| Cloud VPS (2–4 vCPU, 4–8 GB) | 40–75 [M estimate] | 40–75 | 75–150 |
| LLM API (explanations only, hard-capped) | 0–20 | 20–40 | 40–80 |
| Telegram Bot API | 0 | 0 | 0 |
| **Total (SAR)** | **≈ 40–95** | **≈ 340–395** | **≈ 1,435–1,550** (Pro) |
| **% of 5,000 SAR / month** | **0.8–1.9%** | **6.8–7.9%** | **≈ 29–31%** |

**Recommended path:**

1. **Milestones 2–8 on Tier 0.** Build the US side end to end on free data. Build the Saudi
   connector against the SAHMK Free plan, whose response shape is the same with
   `is_delayed: true` [V].
2. **Buy one month of SAHMK Starter** when Saudi backtesting starts (Milestone 7), to pull daily
   history. Whether stored history may be kept after cancelling depends on SAHMK's Developer
   Usage Terms, which have not been read yet [?] (backlog M1-07). The FAQ allows internal storage
   "for calculations, analysis, testing", without redistribution [V].
3. **Move to Tier 1** only for Milestone 9 (live paper trading), and only if the backtests pass
   their validation gates.
4. **Never move to Tier 2** unless measured paper and pilot results show that net expectancy
   covers the extra cost with margin.

Trading costs, illustrative:

- **Tadawul:** an assumed all-in round trip of about 0.26–0.35% including VAT, on a 2,500 SAR
  position, is about 7–9 SAR. Against 25–50 SAR of planned risk, fees take about 15–35% of the
  risk budget. That is why RISK_POLICY §4 requires reward-to-risk after fees, not before.
- **US:** per-order minimums and the SAR→USD conversion cost dominate on 300–600 USD positions.
  Exact fees depend on the broker you confirm [?].

## 5. Technical feasibility

| Capability | Feasible? | Constraint |
|---|---|---|
| Tadawul daily OHLCV + fundamentals | Yes (Starter) | Daily history depth not stated by SAHMK [?]. Financials up to 3 years on Starter [V] |
| Tadawul real-time + depth | Technically yes | Pro and above. Depth needs a separate entitlement request, top-5 levels (top-20 Premium) [V]. Cost-prohibitive |
| Tadawul via Twelve Data | Possibly | XSAU is listed in Twelve Data's exchange catalogue [V]. Plan level (Pro) only from a search snippet [S]. Delay type unknown [?] |
| US EOD/delayed history | Yes | Massive Basic: 2 years EOD, 5 calls/min. Starter: 5 years, 15-min delayed, minute aggregates [V] |
| US real-time quotes | Yes, limited | Twelve Data Basic: real-time US equities at 8 credits/min [V]. Venue and consolidation method unknown, so data is tagged `quality=unverified_consolidation` until confirmed [?] |
| Corporate actions (US) | Yes | Included on all Massive stock plans, Basic included [V] |
| News: SEC EDGAR | Yes, free | Fair-access rate limits and a declared User-Agent required [M] |
| News: Saudi disclosures | Partially | SAHMK event endpoint (FINANCIAL_REPORT, DIVIDEND_ANNOUNCEMENT, STOCK_SPLIT; AI-generated summaries) [V]. Plan tier not confirmed [?]. **AI-generated summaries are not primary sources** and are labelled as such |
| Survivorship-free universe | Unknown | Delisted coverage unverified for every provider [?]. Each backtest report states this |
| Telegram notifications | Yes | Official Bot API |

## 6. Main risks

| Risk | Impact | Mitigation |
|---|---|---|
| Data costs exceed trading profit | Net-negative economics | Tiered plan. Upgrade only on measured evidence (§4) |
| Delayed data mistaken for live | Bad entries | `is_delayed` and `freshness_ms` on every record. The freshness gate blocks BUY signals (RISK_POLICY §6) |
| Overfitting / false edge | Losses | Walk-forward and out-of-sample tests, minimum trade counts, at least 4 weeks of paper trading |
| Small samples | False confidence | Confidence intervals reported. "Insufficient evidence" is a valid verdict |
| Licence breach | Legal | Read each provider's terms before integrating (M1-07). Personal, internal, non-display use only |
| LLM hallucination | Invented numbers | The LLM never produces prices, sizes or limits. Numbers in its text are checked against the structured payload |
| Single VPS outage | Missed alerts | External uptime ping, health checks, outage alert, daily off-site backups |

## 7. Decisions requested from the investor

1. **Approve the cost-tiered plan**: Tier 0 now, Tier 1 only for paper trading after backtests pass.
2. **Approve swing and momentum on daily bars as the core strategies**, with Tadawul intraday deferred and US intraday research-only.
3. **Confirm your brokers**: your Tadawul broker, and whether you have or can open a US-capable account (Sahm Capital or other).
4. **Approve the starting risk settings** in RISK_POLICY.md.
5. **Choose a VPS provider and region**.
6. **Authorise free-tier sign-ups** (SAHMK Free, Twelve Data Basic, Massive Basic, Telegram bot) so integrations can be tested against real providers.

## 8. Revised plan: zero-cost open sources (investor decision, 2026-11-29)

The investor declined paid data subscriptions. The system will collect data only from free,
publicly reachable sources. These sources were tested from the server on 2026-11-29:

| Need | Free source | Test result |
|---|---|---|
| Tadawul prices + history | Yahoo Finance chart endpoint (`2222.SR` style symbols) | **Works.** Aramco returned 1,247 daily bars (about 5 years), SAR, Asia/Riyadh |
| US prices + history | Yahoo Finance; Twelve Data Basic (free key); Massive Basic (free key) | Yahoo **works** (AAPL). Others need a free sign-up |
| Saudi news | Argaam RSS | **Reachable** (HTTP 200) |
| Saudi official announcements | saudiexchange.sa | **Blocks automated access** (HTTP 403). Not scraped |
| US filings | SEC EDGAR (official, free) | **Works** |
| Economic and central-bank news | Public RSS feeds (SAMA, US Federal Reserve, others) | To be tested in M3 |
| Stooq | stooq.com CSV | Returned no data. Not used |

**Limits the investor accepts with this choice:**

1. **Yahoo Finance has no official public API.** The endpoint is unofficial and has no service
   guarantee. It can change or block requests without notice, and Yahoo's terms restrict
   automated use. The system treats it as best effort: it cross-checks prices against a second
   free source and stops BUY signals when the feed fails.
2. **Free prices are delayed** (usually about 15–20 minutes). That is acceptable for swing
   trading on daily bars. It is **not** acceptable for intraday trading, so intraday stays
   disabled.
3. **No guaranteed accuracy or corporate-action adjustment.** Splits and dividends are checked
   against announcements, and suspicious bars are flagged.
4. Sites that block automated access, or whose terms forbid it, are not scraped.

**Cost under this plan:** data 0 SAR. The cloud server (~40–75 SAR/month) and an optional AI
text service remain.

## 9. Deployment on the investor's laptop (investor decision, 2026-11-29)

No cloud server for now. The whole system runs on the investor's personal laptop with Docker.

- **Total running cost: 0 SAR** (free data, own hardware). An optional AI text service may be added later.
- **No public exposure.** The dashboard is served only on the laptop (`localhost`). Telegram
  alerts still reach the phone, because the bot connects *out* to Telegram and needs no open port.
- **Limits accepted:** the system runs only while the laptop is on, awake and online. Sleep,
  shutdown, updates or Wi-Fi loss stop monitoring. Mitigations:
  - a heartbeat message on Telegram when the system starts and stops;
  - an alert when a data feed goes stale;
  - catch-up processing of missed daily bars on restart;
  - power settings that keep the laptop awake while plugged in.
- **Moving to a VPS later** needs no code changes, because the same Docker Compose stack runs on both.

## 10. Investor answers (2026-11-29)

| Item | Answer | Design consequence |
|---|---|---|
| Laptop | Windows, 16 GB RAM | Docker Desktop on WSL 2. Memory budget about 4–6 GB for the stack (Postgres, Redis, API, workers, UI). One-click start/stop scripts (`start.bat` / `stop.bat`) |
| Risk budget | "Lightly flexible" | Default 0.5% per trade (25 SAR), adjustable in Settings up to a **hard ceiling of 1% (50 SAR)**. The 2% daily loss limit stays fixed. Changes are logged |
| Broker | **Al Rajhi Capital** | Manual execution only (no retail API found). Fee model configured for Al Rajhi |

**Al Rajhi Capital fees:** the official fee page rejects automated access (HTTP 403 / "Request
Rejected"), so the exact rate is not verified. The CMA publishes a share-trading commission of
0.00105 (10.5 bps) as a maximum that brokers may reduce [S]. Until the investor provides a real
trade confirmation (contract note), the system uses a **conservative assumption of 0.155% per side
+ 15% VAT on the commission**, a published rate of another Saudi broker [S]. Fees are a setting,
not hard-coded. US-market fees through Al Rajhi are unknown [?].

## 11. US as the primary market (investor decision, 2026-11-29)

- **Data:** US coverage from free sources is the strongest available. Yahoo has decades of daily
  history. SEC EDGAR gives official filings. Twelve Data Basic (real-time quotes, free key) and
  Massive Basic (EOD, corporate actions, free key) serve as cross-checks.
- **Session in Riyadh time:** 17:30–00:00 (early November to mid-March, US standard time) and
  16:30–23:00 (mid-March to early November). The laptop must be on in the evening for monitoring.
  Swing signals are computed after the US close and are ready before the next session.
- **Account size in USD:** 5,000 SAR ≈ 1,333 USD. Per-trade risk 25–50 SAR ≈ 6.7–13.3 USD.
  Positions will be small, so per-order minimum fees matter a lot.
- **Al Rajhi Capital US fees are unknown** [?]. Other Saudi brokers publish about 1.99 USD minimum
  per US order [S]. Until a real contract note is provided, the system assumes **2 USD minimum
  per order or 0.01 USD per share, whichever is higher, plus FX conversion cost**. A swing trade
  whose expected net profit does not clear these costs is rejected (RISK_POLICY §4).
- **Cash account, T+1 settlement:** sale proceeds are usable the next business day. The
  portfolio engine tracks settled and unsettled cash separately.

