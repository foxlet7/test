# Backtesting Reports

## Investment engine intel-1 (2026-12-01)

### Results (walk-forward, Jan 2017 to Nov 2026, point-in-time data)

Each month-end the engine scored the universe using only information available then (SEC facts by
filing date), made its decisions, and a portfolio of the investor's real size executed them at the
next open: US 881.51 USD with 2.07 USD per order, Saudi 5,000 SAR with 0.18% per order. Thesis
invalidation was checked daily.

| Same period | US: total / per year / max drawdown | Saudi: total / per year / max drawdown |
|---|---|---|
| Old engine (S2, 0.5–1% risk) | −63% to −77% / −9.5% to −13.6% / −66% to −77% | +21% to +47% / +1.9% to +4.0% / −4% to −10% |
| **New engine intel-1** (v0.6.1, with the affordability rule) | **+123.1% / +8.4% / −31.0%** (93 orders, 193 USD fees). v0.6.0 without the rule: +72.5% / +5.7% | **+105.4% / +7.5% / −31.0%** (159 orders) |
| New engine without fundamentals and catalysts | +36.8% / +3.2% / −25.7% | n/a (no Saudi fundamentals) |
| Buy and hold SPY (1 order) | +173.1% / +10.7% / −28.4% | — |
| Equal weight of all stocks (no costs; inflated by survivorship) | +416% / +18.0% / −37.9% | +134.7% / +9.0% / −34.1% |

**Does the score predict returns?** Monthly rank correlation between score and later returns:

| Market | 3 months | 6 months | 12 months |
|---|---|---|---|
| US (319 stocks) | −0.016 (t −0.5) | −0.003 | −0.021 |
| Saudi (20 stocks) | +0.043 (t 0.8) | +0.106 (t 1.4) | +0.090 |

**No market shows statistically significant predictive power**, so `calibration.json` marks both
as *not validated*. Live confidence is therefore never "High", and every expected-return line
says the score is unproven. By dimension (US), only Risk was significant, and it was *negative*
(t ≈ −2.4): calm, low-volatility stocks lagged during 2017–2026. The weights were **not** changed
to fit this. That would be fitting one decade's result.

**Verdict:**
- The new engine is a large improvement over the old one: positive returns, few trades,
  WAIT/NO TRADE when appropriate, and a −31% max drawdown instead of −66% to −77%.
- In the US it did **not** beat holding an S&P 500 fund (8.4% vs 10.7% a year). In Saudi it roughly matched holding the
  20 stocks equally.
- It is a disciplined analysis and decision tool, not proven stock-picking skill. The decision
  journal and /performance will measure its live record from now on.

Full method: docs/INVESTMENT_ENGINE.md.

## Long-horizon tests on the real US account (881.51 USD, 2.07 USD per order), 2026-12-01

The investor asked for "smart, not quick" trading. All rules were pre-registered before testing.
The period is Sep 2017 to Nov 2026 (after the 200-day warm-up). Prices only (dividends not
included in either side).

| Approach | Total | Per year | Max drawdown | Orders / year | Fees |
|---|---|---|---|---|---|
| S3 monthly ETF rotation, best 2 of 15 (+TLT/GLD when risk-off) | +4.1% | +0.4% | −26.3% | 17.8 | 339 USD |
| S3 variant, best 1 | +26.2% | +2.6% | −26.4% | 12.3 | 234 USD |
| **Buy and hold SPY** | **+164.5%** | **+11.1%** | −30.2% | 1 order | 2 USD |
| Buy and hold QQQ | +350.4% | +17.8% | −35.6% | 1 order | 2 USD |
| SPY, held only above its 200-day average (checked monthly) | +73.9% | +6.2% | −21.9% | 2.1 | 39 USD |
| QQQ, held only above its 200-day average (checked monthly) | +199.1% | +12.6% | −27.2% | 1.4 | 27 USD |

**Finding:** on this account, buying a broad index fund once and holding it beat every active
rule tested (S1, S2, S3) by a wide margin. The monthly trend filter reduced the worst drop by
8–9 points but cost about 5 points of return per year.

**Caveats:** one decade, and an exceptionally strong one for US tech (QQQ). Past results do not
guarantee future ones. QQQ is concentrated in a few large tech companies.

Variants tested in total: 10 (S1 and S2 on two markets, the US risk levels, S3 top 2 and top 1,
SPY/QQQ timing).

## Summary of all tests so far (2026-11-30)

Variants tested: **4** (two rules × two markets). Rule parameters were fixed before each first test
and never tuned. The real Al Rajhi Capital US fee is **2.07 USD per order** (from the investor's
contract note: 89.09 USD order, 1.80 + 15% VAT, apparently a minimum).

| Rule | Market | Raw edge per trade | 10 years on 5,000 SAR after fees (0.5% / 1% risk) | Verdict |
|---|---|---|---|---|
| S1 swing pullback | US | +0.115 R | −57% / −71% | Rejected |
| S2 slow trend | US | +0.203 R | −32% / −22% | Rejected: the 2.07 USD minimum fee is about 0.6 R per round trip at 25 SAR risk |
| S1 swing pullback | Saudi | +0.058 R (not significant) | −12% / −22% | Rejected |
| **S2 slow trend** | **Saudi** | **+0.222 R** (95%: +0.153 to +0.291) | **+21% / +47%** (max drawdown −4.4% / −9.8%) | **Passed backtest → practice (paper) phase** |

### S2 Saudi details
- 20 Saudi large caps, 2016–2026, bars flagged SUSPECT (placeholder rows) excluded.
- Fees assumed at 0.155% + 15% VAT per order, plus 0.1% slippage. **Al Rajhi's Saudi rate is not verified.**
- Positive after fees in every window at 1% risk: 2016–19 +21.6%, 2020–22 +17.9%, 2023–26 +2.9%.
- **Warning:** the raw edge in 2023–2026 alone is **negative** (−0.105 R, 95%: −0.208 to −0.001).
  The recent period is weak, so practice trading must confirm the rule still works.
- Robustness (1% risk): ATR stop ×2.4: +30.5%. ×3.6: +48.5%. Breakout 80 days: +55.5%.
  Breakout 120 days: +47.2%. **Fees doubled: +36.0%.** No variation turned negative.
- About 11 trades a year, so practice will need months to reach 20 trades.
- Caveats: survivorship bias (today's large caps), no Saudi market-index filter (TASI not
  collected yet), Saudi calendar gaps before 2021, unofficial free data.
- "_usd" fields in the Saudi JSON output are in SAR (the account currency for that run).

### Practical conclusion
At this account size, frequent trading in US stocks cannot overcome the 2.07 USD minimum fee.
The only tested approach that survives fees is the slow trend rule in the **Saudi** market.

## S1 Swing Pullback v1: US. Result: **NOT APPROVED** (2026-11-29)

**Rule** (fixed before testing, not optimised): see `backend/app/strategies/swing_pullback.py`.
In short: buy the next open after a stock in a confirmed uptrend (close > 50-day > 200-day
average, 50-day rising, SPY above its 200-day) pulls back (RSI(14) < 45 in the last 5 days) and
then closes above the previous day's high. Stop below the 5-day low (at least 1 ATR). Target 2R.
Exit on stop, target, close below the 50-day average, or after 15 days.

**Data:** 40 US large caps, about 10 years of daily prices (2016–2026) from the free source,
bars marked SUSPECT excluded. Code commit `d368811` + backtest module.

### 1. Raw edge (every setup, no account limits, no fees)

| Period | Setups | Win rate | Avg result per trade | 95% range |
|---|---|---|---|---|
| All | 1,304 | 37.4% | **+0.115 R** | +0.064 to +0.166 R |
| 2016–2019 | 381 | 44.4% | +0.184 R | +0.089 to +0.278 |
| 2020–2022 | 382 | 33.5% | +0.065 R | −0.028 to +0.158 (not significant) |
| 2023–2026 | 541 | 35.3% | +0.101 R | +0.021 to +0.181 |

The rule has a **small positive edge** (about 1/9 of the risked amount per trade), and it is
weaker in 2020–2022.

### 2. On the investor's account (1,333 USD, 2 positions max, all 10 years)

| Scenario | Trades | Before fees | Fees | **After fees** | Max drawdown |
|---|---|---|---|---|---|
| 0.5% risk (25 SAR), 2 USD per order | 209 | +93 USD | 836 USD | **−743 USD (−56%)** | −56% |
| 0.5% risk, 1 USD per order | 234 | +114 USD | 468 USD | **−354 USD (−27%)** | −28% |
| 1% risk (50 SAR), 2 USD per order | 257 | +97 USD | 1,028 USD | **−931 USD (−70%)** | −71% |
| 0.5% risk, **no fees, no slippage** | 263 | +156 USD | 0 | **+156 USD (+11.7% in 10 years)** | −4.5% |

### 3. Why it fails: fees versus trade size

- Risking 25 SAR (6.67 USD) per trade buys only **about 2–3 shares** of a large-cap stock.
- A buy plus a sell costs about **4 USD** at 2 USD per order. That is **0.6 R per trade**, more
  than five times the edge (0.115 R).
- Even with zero fees the result is +1.1% a year: not worth the risk and effort.
- 400–600 signals could not even be taken, because one share's risk was larger than the
  25 SAR budget.

### 4. Caveats (these make the real results *worse*, not better)

- **Survivorship bias:** the 40 stocks are *today's* well-known large caps. Stocks that failed
  are missing, which flatters the edge.
- Prices are from an unofficial free source and are not dividend-adjusted.
- The Al Rajhi Capital US fee is **unknown**. The 1–2 USD scenarios are assumptions.
- Variants tested so far: **1** (this one). No parameters were tuned.

### Decision

**S1 v1 is not approved.** No BUY/SELL signals will be sent from it. Status: RESEARCH → REJECTED.

### What would change the picture

1. **The real fee.** With ~0 commission the rule is barely positive. With 1–2 USD it loses.
2. **Fewer, bigger trades:** a slower rule (hold weeks to months) where the average winner is
   many times the fee. That is the next candidate, to be pre-registered before testing.
3. **More risk per trade** is *not* the answer: 1% risk lost more, because more trades were
   taken and fees still dominated.
