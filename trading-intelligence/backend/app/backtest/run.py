"""Run the 10-year test from the database. Usage: python -m app.backtest.run [--market US]"""

from __future__ import annotations

import argparse
import json
from datetime import date

import pandas as pd
from sqlalchemy import text

from app.backtest.engine import Account, edge_trades, metrics, r_summary, run
from app.db import get_engine
from app.strategies import swing_pullback as s1
from app.strategies import trend_breakout as s2

STRATEGIES = {"S1": s1, "S2": s2}

WINDOWS = [(date(2016, 1, 1), date(2019, 12, 31)), (date(2020, 1, 1), date(2022, 12, 31)), (date(2023, 1, 1), date(2026, 12, 31))]


def load(market: str) -> tuple[dict[str, pd.DataFrame], pd.Series]:
    mics = ("XNAS", "XNYS", "ARCX") if market == "US" else ("XSAU",)
    with get_engine().connect() as c:
        rows = c.execute(
            text(
                """
                SELECT s.symbol, s.is_benchmark, s.added_by, (c.ts AT TIME ZONE e.tz)::date AS d,
                       c.open::float8 o, c.high::float8 h, c.low::float8 l, c.close::float8 cl, c.volume::float8 v
                FROM candles c JOIN securities s ON s.id = c.security_id JOIN exchanges e ON e.mic = s.exchange_mic
                WHERE c.interval = '1d' AND c.quality <> 'SUSPECT' AND s.exchange_mic = ANY(:m) AND s.active
                ORDER BY s.symbol, c.ts
                """
            ),
            {"m": list(mics)},
        ).all()
    df = pd.DataFrame(rows, columns=["symbol", "bench", "added_by", "d", "open", "high", "low", "close", "volume"])
    data, bench = {}, None
    for (sym, is_bench, added_by), g in df.groupby(["symbol", "bench", "added_by"]):
        g = g.set_index("d")[["open", "high", "low", "close", "volume"]]
        if is_bench and sym in ("SPY", "2222"):
            bench = g
        if not is_bench and added_by == "seed":
            data[sym] = g
    if market == "SA":
        bench = None
    regime = s1.market_ok(bench) if bench is not None else pd.Series(True, index=sorted({d for g in data.values() for d in g.index}))
    return data, regime


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--market", default="US")
    ap.add_argument("--strategy", default="S1", choices=sorted(STRATEGIES))
    args = ap.parse_args()
    strat = STRATEGIES[args.strategy]
    data, regime = load(args.market)
    params = strat.Params()
    report: dict = {"strategy": strat.NAME, "version": strat.VERSION, "params": params.as_dict(), "symbols": len(data)}

    rs = edge_trades(data, regime, params, strategy=strat)
    report["edge_all"] = r_summary(rs)
    report["edge_by_window"] = {
        f"{a.year}-{b.year}": r_summary(edge_trades(data, regime, params, a, b, strategy=strat)) for a, b in WINDOWS
    }

    if args.market == "SA":
        # Saudi: amounts in SAR. Assumed all-in 0.155% + 15% VAT on the commission per order
        # (published rate of another Saudi broker; Al Rajhi's own rate is not verified).
        sa_fee = 0.00155 * 1.15
        base = dict(start_equity=5000.0, fee_min=0.0, fee_per_share=0.0, fee_pct=sa_fee, slippage_pct=0.001)
        accounts = {
            "saudi_fee_risk_0.5pct": Account(**base),
            "saudi_fee_risk_1pct": Account(**base, risk_pct=0.01),
            "no_fees_risk_0.5pct": Account(start_equity=5000.0, fee_min=0.0, fee_per_share=0.0, slippage_pct=0.0),
            "no_fees_risk_1pct": Account(start_equity=5000.0, fee_min=0.0, fee_per_share=0.0, slippage_pct=0.0, risk_pct=0.01),
        }
    else:
        # Al Rajhi Capital US: 2.07 USD per order seen on a contract note (1.80 + 15% VAT, a minimum).
        alrajhi = dict(fee_min=2.07, fee_per_share=0.0)
        accounts = {
            "alrajhi_fee_risk_0.5pct": Account(**alrajhi),
            "alrajhi_fee_risk_1pct": Account(**alrajhi, risk_pct=0.01),
            "no_fees_risk_0.5pct": Account(fee_min=0.0, fee_per_share=0.0, slippage_pct=0.0),
            "no_fees_risk_1pct": Account(fee_min=0.0, fee_per_share=0.0, slippage_pct=0.0, risk_pct=0.01),
        }
    scenarios = {}
    for name, acct in accounts.items():
        res = run(data, regime, params, acct, strategy=strat)
        m = metrics(res.trades, res.equity, acct.start_equity)
        m.update(skipped_too_small=res.skipped_too_small, skipped_gap=res.skipped_gap, skipped_no_slot=res.skipped_no_slot)
        m["by_window"] = {}
        for a, b in WINDOWS:
            tr = [t for t in res.trades if a <= t.exit_date <= b]
            eq = res.equity[(res.equity.index >= a) & (res.equity.index <= b)]
            mm = metrics(tr, eq, float(eq.iloc[0]) if len(eq) else acct.start_equity)
            m["by_window"][f"{a.year}-{b.year}"] = {k: mm.get(k) for k in ("trades", "avg_r_net", "net_pnl_usd", "total_return_pct", "max_drawdown_pct")}
        scenarios[name] = m
    report["account_scenarios"] = scenarios
    print(json.dumps(report, indent=2, default=str))


if __name__ == "__main__":
    main()
