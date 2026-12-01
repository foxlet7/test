"""Unified investment score: six dimensions, each 0–100, combined with research weights.

Most components are cross-sectional percentiles (how a stock compares with the rest of its market
on the same day), so a score means "better or worse than the alternatives now", not a probability.
Weights are initial hypotheses (investor brief) and are validated, not tuned, in app.intel.backtest.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

from app.intel.features import Universe, catalysts_at, fundamentals_at

WEIGHTS = {"market": 0.15, "fundamentals": 0.20, "technical": 0.20, "participation": 0.15, "catalysts": 0.15, "risk": 0.15}
ENGINE_VERSION = "intel-1"


def pct(s: pd.Series, higher_is_better: bool = True) -> pd.Series:
    """Percentile rank 0–100 among non-missing values."""
    r = s.rank(pct=True, na_option="keep") * 100
    return r if higher_is_better else 100 - r + (100 / max(s.notna().sum(), 1))


def _avg(*cols: pd.Series) -> pd.Series:
    return pd.concat(cols, axis=1).mean(axis=1, skipna=True)


@dataclass
class MarketView:
    score: float
    regime: str
    trend_up: bool
    breadth: float
    vol_regime_pct: float
    notes: list[str]


def market_view(u: Universe, t: date) -> MarketView:
    ix = u.index[u.index.index <= t]
    last = ix.iloc[-1]
    trend_pts = 40 * (last["close"] > last["sma200"]) + 30 * (last["sma50"] > last["sma200"]) + 30 * (last["sma200_slope"] > 0)
    above = [p.loc[:t].iloc[-1]["close"] > p.loc[:t].iloc[-1]["sma200"] for p in u.prices.values()
             if len(p.loc[:t]) and pd.notna(p.loc[:t].iloc[-1]["sma200"])]
    breadth = 100 * float(np.mean(above)) if above else 50.0
    vol_hist = ix["vol60"].dropna().iloc[-756:]
    vol_pct = float((vol_hist <= last["vol60"]).mean() * 100) if len(vol_hist) else 50.0
    score = 0.45 * trend_pts + 0.40 * breadth + 0.15 * (100 - vol_pct)
    notes = [("the market has been rising for months" if last["close"] > last["sma200"] else "the market has been falling for months"),
             f"{breadth:.0f}% of stocks are in a long-term rise"]
    if vol_pct >= 85:
        notes.append("prices are moving more wildly than usual")
    elif vol_pct <= 25:
        notes.append("prices are calm")
    if score >= 65:
        regime = "rising"
    elif score >= 45:
        regime = "mixed"
    elif score >= 30:
        regime = "weak"
    else:
        regime = "falling"
    if vol_pct >= 85:
        regime += " and jumpy"
    return MarketView(round(float(score), 1), regime, bool(last["close"] > last["sma200"]), round(breadth, 1),
                      round(vol_pct, 1), notes)


def snapshot(u: Universe, t: date, with_fundamentals: bool = True) -> tuple[pd.DataFrame, MarketView]:
    """One row per stock with raw evidence and the six dimension scores, using data up to t only."""
    mv = market_view(u, t)
    ix = u.index[u.index.index <= t]
    rows = []
    for sym, p in u.prices.items():
        p = p[p.index <= t]
        if len(p) < 210 or p.index[-1] < t - pd.Timedelta(days=7):
            continue  # not enough history or no recent price
        last = p.iloc[-1]
        if pd.isna(last["sma200"]) or pd.isna(last["atr14"]):
            continue
        m = u.meta.loc[sym]
        r = {"symbol": sym, "id": int(m["id"]), "mic": m["mic"], "name": m["name"], "sector": m["sector"],
             "price": float(last["close"]), "price_date": p.index[-1], **{k: float(last[k]) for k in (
                 "sma50", "sma200", "sma200_slope", "atr14", "ret21", "ret63", "ret126", "mom_12_1", "high252", "low60",
                 "vol60", "dd252", "dollar_vol20", "updown_vol50", "cmf20", "obv_slope50", "rvol20", "ext_atr")}}
        r["rel_strength_126"] = r["ret126"] - float(ix["close"].iloc[-1] / ix["close"].iloc[-127] - 1) if len(ix) > 127 else np.nan
        rets = p["close"].pct_change().iloc[-252:]
        mret = ix["close"].pct_change().reindex(rets.index)
        r["beta"] = float(rets.cov(mret) / mret.var()) if mret.var() and mret.notna().sum() > 100 else np.nan
        if with_fundamentals:
            r.update({f"f_{k}": v for k, v in fundamentals_at(u.fundamentals.get(r["id"]), t, r["price"]).items()})
            cat = catalysts_at(u.filings.get(r["id"]), p, ix, t)
            r["c_events"] = cat["events"]
            r["c_reaction"] = cat.get("earnings_reaction")
            r["c_next_report"] = cat.get("next_report_est")
            r["c_has_data"] = r["id"] in u.filings
        rows.append(r)
    df = pd.DataFrame(rows).set_index("symbol") if rows else pd.DataFrame()
    if df.empty:
        return df, mv

    # A. Market environment: the market itself plus the stock's sector strength
    sector_ret = df.groupby("sector")["ret63"].transform("median") if df["sector"].notna().any() else df["ret63"]
    df["s_market"] = 0.7 * mv.score + 0.3 * pct(sector_ret.fillna(df["ret63"]))

    # B. Fundamentals: quality 40%, growth 30%, valuation 30% (valuation discounted if quality is poor)
    has_f = [c for c in ("f_net_margin", "f_roe", "f_rev_growth", "f_earnings_yield") if c in df]
    if has_f:
        col = lambda c: df[c] if c in df else pd.Series(np.nan, index=df.index)  # noqa: E731
        quality = _avg(pct(col("f_net_margin")), pct(col("f_fcf_margin")), pct(col("f_roe")), pct(col("f_liab_to_assets"), False))
        growth = _avg(pct(col("f_rev_growth")), pct(col("f_ni_growth")))
        value = _avg(pct(col("f_earnings_yield")), pct(col("f_fcf_yield")), pct(col("f_sales_yield")))
        value = value.where(quality >= 35, np.minimum(value, 50))  # cheap for a reason: no credit for low quality
        n_avail = df[[c for c in df.columns if c.startswith("f_") and c not in ("f_fy_end", "f_market_cap")]].notna().sum(axis=1)
        df["s_fundamentals"] = (0.4 * quality.fillna(50) + 0.3 * growth.fillna(50) + 0.3 * value.fillna(50)).where(n_avail >= 4)
        df["f_quality"], df["f_growth"], df["f_value"] = quality, growth, value
    else:
        df["s_fundamentals"] = np.nan

    # C. Technical structure: trend 35%, 12-1 momentum 25%, relative strength 20%, closeness to 52-week high 20%
    trend = 40 * (df["price"] > df["sma200"]) + 30 * (df["sma50"] > df["sma200"]) + 30 * (df["sma200_slope"] > 0)
    near_high = ((df["price"] / df["high252"] - 0.75) / 0.20).clip(0, 1) * 100
    df["s_technical"] = 0.35 * trend + 0.25 * pct(df["mom_12_1"]) + 0.20 * pct(df["rel_strength_126"]) + 0.20 * near_high

    # D. Participation (volume evidence, NOT a claim about who is buying)
    df["s_participation"] = _avg(pct(df["updown_vol50"]), pct(df["cmf20"]), pct(df["obv_slope50"]))

    # E. Catalysts: market reaction to the latest results, only where filings exist
    if with_fundamentals and "c_has_data" in df:
        react = df["c_reaction"].astype(float)
        cat = (50 + (react * 200).clip(-40, 40)).where(react.notna(), 50.0)
        df["s_catalysts"] = cat.where(df["c_has_data"])
    else:
        df["s_catalysts"] = np.nan

    # F. Risk / opportunity: lower volatility and drawdown, deeper liquidity, closer invalidation
    structural = np.where(df["price"] > df["sma200"], np.maximum(df["sma200"], df["low60"]), df["low60"] - 0.5 * df["atr14"])
    # A thesis is not "broken" by normal noise: keep at least 2 typical daily moves (ATR) of room.
    df["invalidation"] = np.minimum(structural, df["price"] - 2 * df["atr14"])
    df["downside_pct"] = (df["price"] - df["invalidation"]) / df["price"]
    risk = _avg(pct(df["vol60"], False), pct(df["dd252"]), pct(df["dollar_vol20"]), pct(df["downside_pct"], False))
    if "c_next_report" in df:
        soon = df["c_next_report"].apply(lambda d: d is not None and pd.notna(d) and 0 <= (d - t).days <= 10)
        risk = risk - 10 * soon
        df["event_risk"] = soon
    else:
        df["event_risk"] = False
    df["s_risk"] = risk.clip(0, 100)

    # Combined score with weights renormalised over available dimensions
    dims = list(WEIGHTS)
    total, wsum = pd.Series(0.0, index=df.index), pd.Series(0.0, index=df.index)
    for d in dims:
        s = df[f"s_{d}"]
        total += s.fillna(0) * WEIGHTS[d]
        wsum += s.notna() * WEIGHTS[d]
    df["score"] = (total / wsum).round(1)
    df["coverage"] = wsum.round(2)  # share of the model that had data (1.0 = all six dimensions)
    return df, mv
