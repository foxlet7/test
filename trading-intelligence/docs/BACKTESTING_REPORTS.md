# Backtesting Reports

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
