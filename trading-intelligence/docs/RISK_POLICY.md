# Risk Policy

Status: v0.2 (2026-12-01): investment-mode sizing added at the investor's request · v0.1 rules kept for the old trade rules · The rules here are enforced in `backend/app/risk/`. No
agent, model or LLM can change them at runtime. Changes need an edit to this document, a version
bump and a config migration that the investor approves.

## 1. Account constraints (hard)

| Rule | Value |
|---|---|
| Starting equity | 5,000 SAR |
| Instruments | Cash equities and ETFs only |
| Leverage / margin / CFDs / options / short selling | **Prohibited** |
| Order execution | Manual by the investor. The system never submits orders |

## 1b. Investment mode (v0.2, used by the investment engine)

The investor asked for portfolio-style decisions instead of short trades. Positions are sized as a
share of the portfolio, and the downside is controlled by the thesis invalidation level:

| Rule | Value |
|---|---|
| Position size | 20% (BUY) / 25% (STRONG BUY) of the portfolio, ×0.6 if volatility > 50% a year |
| Max position | 30% (REDUCE suggested above 40%) |
| Max loss if the thesis is invalidated | **3% of the portfolio per position** (size reduced to respect it) |
| Max holdings | 5 |
| Max sector weight | 50% |
| Costs | shown when > 1% of the position; never the main reason to accept or reject an idea |

This allows a larger loss per position than v0.1 (up to 3% instead of 0.5–1%), with fewer and
longer-held positions. The investor approves every real trade manually.

## 2. Per-trade risk

- Risk per trade = (entry − stop) × quantity + estimated round-trip fees + slippage.
- **Default 0.5% of equity (25 SAR).** The investor may adjust it in Settings up to a **hard ceiling
  of 1.0% (50 SAR)**. Every change is audit-logged. The system never changes it on its own.
- Quantity = floor(risk budget ÷ per-share risk including costs), capped by the exposure and
  liquidity rules below. If the result is 0, the outcome is **NO TRADE**.
- The stop must be defined before entry. A stop may be moved toward the price, never away from it.

## 3. Portfolio limits

| Rule | Initial value |
|---|---|
| Max simultaneous open positions | 2 |
| Max position notional | 50% of equity |
| Max total invested exposure | 100% of equity (no leverage), configurable down |
| Correlated positions | Two positions in the same sector or market with 60-day return correlation > 0.7 count as one for exposure, and the second is rejected if it breaches limits |
| Liquidity | Position ≤ 1% of the 20-day median daily value traded. Spread ≤ strategy maximum |
| FX | US trades are sized after SAR→USD conversion cost. USD cash is tracked separately |

## 4. Trade quality gates

- **Net reward:risk to Target 1, after fees and slippage, must be ≥ 1.5.** A candidate that
  passes only before costs is rejected.
- Expected net return is positive using the strategy's *validated* (out-of-sample) win rate and
  payoff. Without a validated estimate, the signal can only be WATCHLIST.
- No entry within N minutes of the open or close auctions unless the strategy allows it.
- No new swing entries ahead of known earnings or dividend events unless the strategy explicitly
  models event risk.

## 5. Loss limits and circuit breakers

| Breaker | Trigger | Effect |
|---|---|---|
| Daily loss | Realised + unrealised P/L ≤ −2% of start-of-day equity | Block all new BUY signals until the next session **and** investor acknowledgement |
| Weekly loss | ≤ −4% | Block BUY signals until investor review |
| Drawdown | ≤ −10% from equity peak | Switch to PAPER mode. Strategy review required |
| Consecutive losses | 4 in a row on one strategy | Suspend that strategy pending review |
| Data quality | Required feed stale or failing | Block BUY signals for the affected market. SELL/stop alerts continue from the best available data, labelled as such |

## 6. Freshness tolerances (initial)

| Strategy | Max data age for a BUY signal | Delayed data allowed? |
|---|---|---|
| Swing (daily bars) | Bar for the last completed session. Quote ≤ 20 min during the session | Yes, labelled "DELAYED" |
| Momentum | Quote ≤ 5 min | No |
| Intraday | Quote ≤ 5 s | No (disabled at Tier 0 and Tier 1) |

## 7. Prohibited behaviour (hard)

- Increasing size after losses (martingale).
- Averaging down into a losing position.
- Automatically changing parameters after recent wins or losses.
- Recommending a buy only because the price rose.
- Publishing a BUY that contradicts an active SELL on the same symbol without an explicit
  "conditions changed" explanation that references the triggering data.

## 8. Manual-execution safeguards

- Acknowledging an alert **does not** mean the trade was executed.
- A position exists only when the investor records an execution: price, quantity, fees, time and
  broker.
- Differences between the planned and recorded fill beyond tolerance are flagged for review.
