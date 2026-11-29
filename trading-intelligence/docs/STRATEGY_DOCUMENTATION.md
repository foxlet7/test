# Strategy Documentation

Status: DRAFT. **No strategy has been backtested yet. No performance claims exist.**

Every strategy has its own versioned parameters, market-specific config, its own backtests and
its own metrics. A strategy's status moves through:
`RESEARCH → BACKTEST_PASSED → PAPER → PAPER_PASSED → ADVISORY → SUSPENDED/RETIRED`.

## 1. Validation gates (all strategies)

To move from RESEARCH to BACKTEST_PASSED, a strategy must meet all of these:

- Walk-forward test with at least 3 out-of-sample windows. Parameters are fixed inside each window.
- At least 100 out-of-sample trades in total for daily-bar strategies, or the result is reported
  as "insufficient evidence".
- Profit factor > 1.2 and positive net expectancy **after** the full cost model, in a majority of
  windows and across at least 2 identified regimes.
- Maximum drawdown within the RISK_POLICY drawdown limit at the policy's risk per trade.
- Robustness: a ±20% change to each key parameter must not flip expectancy negative.
- No look-ahead: signals use bar *t* data and fill at bar *t+1* open, or later, with slippage.
- A deflated Sharpe or a multiple-testing note recording how many variants were tried.

To move from PAPER to PAPER_PASSED:

- At least 4 weeks **and** at least 20 paper trades, extended until both are met.
- Paper results lie within the backtest's 90% expectancy confidence interval.

## 2. Strategy families

### S1 Swing (core, both markets)

- **Universe:** liquid equities (liquidity rule in RISK_POLICY §3). Tadawul Main Market. US
  large and mid caps.
- **Setups:** pullback within an uptrend (price > 50-day EMA > 200-day EMA, RSI(14) pulled back to
  40–50, then a reversal bar); support-zone reversal; breakout from a multi-week base on rising
  relative volume.
- **Entry:** next session, within a range defined by the setup bar. The signal expires at the end
  of the next session.
- **Stop:** below the swing low or support, at least 1×ATR(14).
- **Targets:** T1 = 1.5–2R (partial sell), T2 = prior high or 3R. Trailing stop after T1.
- **Max holding period:** 15 sessions.
- **Event risk:** earnings or dividend dates inside the holding window reduce size or block entry.

### S2 Momentum (both markets)

- Relative strength vs. index and sector (63/126-day), volume acceleration, and breakout
  confirmation by a close above resistance on relative volume ≥ 1.5.
- Needs quotes ≤ 5 min old, so it is US-only at Tier 0 (Twelve Data Basic) and Tadawul only from
  Tier 2.

### S3 Intraday (deferred)

- VWAP reclaim and rejection, opening-range breakout, volume expansion.
- **Disabled** for Tadawul (cost and history, see FEASIBILITY_STUDY §1). Research-only for the US
  until real-time data with enough intraday history is justified.

## 3. Regime filter (Agent F)

Inputs are the index trend (50/200-day), realised volatility percentile and breadth. Swing and
momentum long entries are allowed only in non-bearish regimes unless the strategy is validated
for that regime.
