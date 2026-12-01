"""Walk-forward validation of the investment engine. Usage: python -m app.intel.backtest --market US

Each month-end the engine scores the universe with point-in-time data, makes decisions, and a
portfolio of the investor's real size executes them at the next open with realistic costs.
Also measures whether the score predicts forward returns (rank correlation and score buckets),
and writes a calibration file used by the live engine for expected-return ranges.
"""

from __future__ import annotations

import argparse
import json
import math
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from app.db import get_engine
from app.intel.decisions import Holding, PortfolioContext, decide
from app.intel.features import load_universe
from app.intel.scoring import snapshot

FWD = 63  # ~3 months
BUCKETS = [(0, 45, "<45"), (45, 55, "45–55"), (55, 65, "55–65"), (65, 72, "65–72"), (72, 101, "72+")]
CALIB_PATH = Path(__file__).with_name("calibration.json")


def month_ends(days: list[date]) -> list[date]:
    return [d for d, n in zip(days, days[1:] + [None]) if n is None or n.month != d.month]


def run(market: str, with_fund: bool, equity0: float, fee, start: date, end: date | None = None) -> dict:
    u = load_universe(get_engine(), market)
    days = sorted(u.index.index)
    days = [d for d in days if d >= start and (end is None or d <= end)]
    rebal = set(month_ends(days))
    closes = pd.DataFrame({s: p["close"] for s, p in u.prices.items()}).reindex(days)
    opens = pd.DataFrame({s: p["open"] for s, p in u.prices.items()}).reindex(days)
    idx_close = u.index["close"].reindex(days).ffill()
    marks = closes.ffill()  # value holdings at the last known price on days without a valid bar

    cash, hold, trades, fees_paid = equity0, {}, [], 0.0  # hold: sym -> dict(qty, cost, inval)
    obs, pending, curve = [], [], []
    for i, d in enumerate(days):
        # 1) execute yesterday's orders at today's open
        for side, sym, arg in pending:
            px = opens.at[d, sym]
            if pd.isna(px):
                continue
            if side == "SELL" and sym in hold:
                q = hold[sym]["qty"] if arg == "all" else max(1, hold[sym]["qty"] // 2)
                cash += q * px - fee(q, px)
                fees_paid += fee(q, px)
                trades.append({"sym": sym, "side": "SELL", "d": d, "px": px, "qty": q,
                               "pnl": q * (px - hold[sym]["cost"]) - fee(q, px), "why": arg})
                hold[sym]["qty"] -= q
                if hold[sym]["qty"] <= 0:
                    del hold[sym]
            elif side == "BUY" and sym not in hold:
                want_value, entry_high, inval = arg
                if px > entry_high:
                    continue  # opened above the entry zone: do not chase
                q = math.floor(min(want_value, cash - fee(1, px)) / px)
                if q >= 1:
                    cost = q * px + fee(q, px)
                    cash -= cost
                    fees_paid += fee(q, px)
                    hold[sym] = {"qty": q, "cost": cost / q, "inval": inval}
                    trades.append({"sym": sym, "side": "BUY", "d": d, "px": px, "qty": q, "pnl": 0.0, "why": "entry"})
        pending = []
        equity = cash + sum(h["qty"] * marks.at[d, s] for s, h in hold.items() if pd.notna(marks.at[d, s]))
        curve.append((d, equity))

        # 2) daily: invalidation level broken -> sell at the next open
        for s, h in hold.items():
            c = closes.at[d, s]
            if pd.notna(c) and c < h["inval"]:
                pending.append(("SELL", s, "invalidated"))

        # 3) month end: full analysis and decisions
        if d in rebal:
            df, mv = snapshot(u, d, with_fundamentals=with_fund)
            if df.empty:
                continue
            # forward returns for the evaluation (not visible to the decisions)
            for s, r in df.iterrows():
                c0 = closes.at[d, s]
                row = {"d": d, "sym": s, "score": r["score"],
                       **{k: r[k] for k in r.index if k.startswith("s_")}}
                for h in (63, 126, 252):
                    j = i + h
                    if j < len(days) and pd.notna(c0):
                        c1 = closes.iat[j, closes.columns.get_loc(s)]
                        if pd.notna(c1):
                            row[f"fwd{h}"] = c1 / c0 - 1
                            row[f"mkt{h}"] = idx_close.iat[j] / idx_close.at[d] - 1
                obs.append(row)
            total = equity
            hs = {s: Holding(s, h["qty"], h["cost"], h["qty"] * marks.at[d, s], h["qty"] * marks.at[d, s] / total,
                             df.loc[s, "sector"] if s in df.index else None,
                             float(df.loc[s, "score"]) if s in df.index else None) for s, h in hold.items()}
            rets = closes.iloc[max(0, i - 126): i + 1].pct_change()
            pf = PortfolioContext(total, cash, hs, rets)
            decs = {s: decide(r, mv, pf) for s, r in df.iterrows()}
            for s, dec in decs.items():
                if dec.held and dec.decision == "SELL" and s not in [p[1] for p in pending]:
                    pending.append(("SELL", s, "all"))
                elif dec.held and dec.decision == "REDUCE":
                    pending.append(("SELL", s, "half"))
            buys = sorted([x for x in decs.values() if x.decision in ("STRONG_BUY", "BUY") and not x.held],
                          key=lambda x: -x.score)
            slots = 5 - len(hold)
            for x in buys[:max(slots, 0)]:
                pending.append(("BUY", x.symbol, (x.target_weight * total, x.entry_high, x.invalidation)))
    eq = pd.Series(dict(curve))
    return {"equity": eq, "trades": trades, "fees": fees_paid, "obs": pd.DataFrame(obs)}


def stats(eq: pd.Series) -> dict:
    yrs = (eq.index[-1] - eq.index[0]).days / 365.25
    return {"total_return_pct": round((eq.iloc[-1] / eq.iloc[0] - 1) * 100, 1),
            "cagr_pct": round(((eq.iloc[-1] / eq.iloc[0]) ** (1 / yrs) - 1) * 100, 1),
            "max_drawdown_pct": round(((eq / eq.cummax()) - 1).min() * 100, 1),
            "end_equity": round(float(eq.iloc[-1]), 2)}


def score_quality(obs: pd.DataFrame, h: int = 63, col: str = "score") -> dict:
    """Does a higher score precede better returns over h sessions? Monthly rank correlation + buckets."""
    if obs.empty or f"fwd{h}" not in obs:
        return {}
    if col not in obs or obs[col].notna().sum() == 0:
        return {}
    obs = obs[["d", col, f"fwd{h}", f"mkt{h}"]].dropna()
    obs.columns = ["d", "score", "fwd", "mkt"]
    obs["excess"] = obs["fwd"] - obs["mkt"]
    ics = pd.Series({d: g["score"].rank().corr(g["fwd"].rank()) for d, g in obs.groupby("d") if len(g) > 5}).dropna()
    # months overlap (3-month returns sampled monthly), so use a conservative t-stat with 3x fewer samples
    overlap = max(h / 21, 1)  # overlapping forward windows: count only independent periods
    t_stat = float(ics.mean() / ics.std() * math.sqrt(len(ics) / overlap)) if len(ics) > 3 and ics.std() else 0.0
    buckets = {}
    for lo, hi, label in BUCKETS:
        b = obs[(obs["score"] >= lo) & (obs["score"] < hi)]
        if len(b):
            buckets[label] = {"n": int(len(b)), "median_3m": round(float(b["fwd"].median()), 4),
                              "p25_3m": round(float(b["fwd"].quantile(0.25)), 4), "p75_3m": round(float(b["fwd"].quantile(0.75)), 4),
                              "hit_rate": round(float((b["fwd"] > 0).mean()), 3),
                              "mean_excess_3m": round(float(b["excess"].mean()), 4)}
    top, bottom = buckets.get("72+") or buckets.get("65–72"), buckets.get("<45")
    validated = bool(t_stat > 2 and top and bottom and top["mean_excess_3m"] > bottom["mean_excess_3m"])
    return {"months": int(len(ics)), "mean_rank_corr": round(float(ics.mean()), 4), "t_stat": round(t_stat, 2),
            "share_of_months_positive": round(float((ics > 0).mean()), 3), "buckets": buckets, "validated": validated}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--market", default="US")
    ap.add_argument("--write-calibration", action="store_true")
    ap.add_argument("--full-only", action="store_true")
    args = ap.parse_args()
    start = date(2017, 1, 1)
    if args.market == "US":
        fee = lambda q, px: 2.07 if q > 0 else 0.0  # noqa: E731  Al Rajhi US, per order
        equity0 = 881.51
    else:
        fee = lambda q, px: 0.00155 * 1.15 * q * px  # noqa: E731  assumed Saudi % fee
        equity0 = 5000.0
    out = {"market": args.market, "account": equity0}
    ap2 = {"full": True} if args.market == "SA" or args.full_only else {"full": True, "no_fundamentals_no_catalysts": False}
    variants = ap2
    for name, wf in variants.items():
        r = run(args.market, wf, equity0, fee, start)
        sells = [t for t in r["trades"] if t["side"] == "SELL"]
        out[name] = {**stats(r["equity"]), "start": str(r["equity"].index[0]), "end": str(r["equity"].index[-1]),
                     "orders": len(r["trades"]), "fees": round(r["fees"], 2),
                     "closed_trades": len(sells), "win_rate": round(float(np.mean([t["pnl"] > 0 for t in sells])), 3) if sells else None,
                     "score_quality": score_quality(r["obs"]),
                     "score_quality_6m": score_quality(r["obs"], 126), "score_quality_12m": score_quality(r["obs"], 252),
                     "dimension_rank_corr": {
                         f"{dim}_{h}": {k: v for k, v in score_quality(r["obs"], h, dim).items() if k in ("mean_rank_corr", "t_stat")}
                         for dim in ("s_market", "s_fundamentals", "s_technical", "s_participation", "s_catalysts", "s_risk")
                         for h in (63, 252)}}
        if name == "full" and args.write_calibration:
            cal = json.loads(CALIB_PATH.read_text()) if CALIB_PATH.exists() else {}
            cal[args.market] = {"validated": out[name]["score_quality"]["validated"], **out[name]["score_quality"],
                                "horizon_days": FWD, "period": f"{out[name]['start']}..{out[name]['end']}"}
            CALIB_PATH.write_text(json.dumps(cal, indent=1, default=str))
    print(json.dumps(out, indent=1, default=str))


if __name__ == "__main__":
    main()
