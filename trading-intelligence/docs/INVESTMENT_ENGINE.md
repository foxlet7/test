# Investment Engine (intel-1)

## 1. Audit of the previous engine (2026-12-01)

| Area | Previous engine (S1/S2 + signal engine) | Weakness |
|---|---|---|
| Decision basis | One technical rule (S2: 100-day high + trend) on Saudi stocks | No valuation, fundamentals, catalysts, breadth or volume evidence |
| Market view | SPY vs its 200-day average (US only) | No breadth, volatility regime or Saudi market view |
| Comparing opportunities | Ranked breakouts by 6-month return | Did not compare quality, value or risk |
| Decisions | BUY / SELL / no trade | No STRONG BUY, WATCH, HOLD, REDUCE or AVOID |
| Exits | 3×ATR trailing stop | Could not tell a normal correction from a broken thesis |
| Portfolio | Max 2 positions, % risk per trade | No sector, correlation or "better than what I hold" checks |
| Costs | Rejected trades when fees exceeded the expected gain | Correct for its small edge, but made cost the main filter |
| Learning | Practice account for S2 only | No journal of every decision and thesis |
| Data | Prices only | No fundamentals or filings |

Why fees dominated: the old rules had a small edge per trade (about 0.1–0.2 R) and traded often,
so on an 881 USD account the 2.07 USD minimum fee was 0.3–0.6 R per round trip. The new engine
trades rarely (about 8 orders a year in testing), so costs are shown when material but do not
drive decisions.

## 2. Architecture

```
features.py   point-in-time evidence: prices/indicators, SEC fundamentals (by filing date), SEC filings
scoring.py    market view + six dimension scores (cross-sectional percentiles) → weighted score 0–100
decisions.py  deterministic decisions: STRONG_BUY / BUY / WATCH / HOLD / REDUCE / SELL / AVOID / NO_TRADE,
              entry zone, invalidation level, size, portfolio checks
explain.py    Telegram texts built only from computed evidence
engine.py     daily run per market after the close, append-only decision journal, notifications
backtest.py   walk-forward validation, score-predictiveness tests, calibration file
sec.py        SEC EDGAR client (company facts, filings, sector codes)
```

No language model is used. Every number and every sentence comes from stored data and rules, so
nothing can be invented. Explanations are templates filled with computed evidence.

### Six dimensions (weights are the investor's initial hypotheses, not tuned)

| Dimension | Weight | Evidence |
|---|---|---|
| Market environment | 15% | index trend, breadth (% above 200-day), volatility regime, sector strength |
| Business & value | 20% | quality (margins, ROE, leverage), growth (revenue, earnings), valuation (earnings/FCF/sales yield). Valuation earns no credit when quality is poor ("cheap for a reason") |
| Price structure | 20% | trend structure, 12-1 month momentum, relative strength, distance from 52-week high |
| Participation | 15% | up/down volume ratio, money flow, OBV slope (volume evidence only; never claims "institutions") |
| Catalysts | 15% | SEC 8-K events (results, contracts, M&A), market reaction to the latest results, next report estimate |
| Risk/opportunity | 15% | volatility, drawdown, liquidity, distance to invalidation, event risk |

A dimension without data is excluded and the weights are renormalised. `coverage` records how
much of the model had data and drives the confidence level. Saudi has no free fundamentals or
filings feed, so Saudi scores use four dimensions and confidence is lower.

### Decisions
- **New ideas:** STRONG BUY (score ≥ 72, strong trend, acceptable risk, healthy market), BUY
  (≥ 64), WATCH (≥ 56, or a good idea at a bad price or time), AVOID (< 40 or broken trend), else
  NO TRADE.
  - A stretched price (> 4 ATR above the 50-day) means WAIT for the entry zone.
  - Results within ~10 days downgrade STRONG BUY to BUY.
  - A bearish market turns BUY into WATCH.
  - A full portfolio requires an idea at least 8 points better than the weakest holding.
  - Sector ≥ 50% or correlation > 0.85 with a holding blocks or downgrades.
- **Holdings:**
  - SELL when the thesis is broken (long-term trend down and weak score, or fundamentals collapse).
  - REDUCE for concentration (> 40%), stretched profits, or weakening.
  - HOLD otherwise, including a labelled "normal correction" when the price is below the 50-day
    but above the 200-day average.
- **Sizing:** 20–25% of the portfolio per idea (less if very volatile), capped so that being wrong
  (price reaches the invalidation level) costs at most 3% of the portfolio. Max 5 holdings,
  max 30% per position.

## 3. Validation results (walk-forward, Jan 2017 to Nov 2026, point-in-time data)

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

Variants tested for this engine: 2 (with and without fundamentals/catalysts). Weights were never tuned.
