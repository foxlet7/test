"""Backtest for the monthly ETF rotation, plus buy-and-hold benchmarks. Usage: python -m app.backtest.rotation"""

from __future__ import annotations

import json
import math

import pandas as pd
from sqlalchemy import text

from app.db import get_engine
from app.strategies import etf_rotation as s3


def load_closes() -> tuple[pd.DataFrame, pd.DataFrame]:
    syms = s3.EQUITY_ETFS + s3.DEFENSIVE_ETFS
    with get_engine().connect() as c:
        rows = c.execute(text(
            """SELECT s.symbol, (c.ts AT TIME ZONE 'America/New_York')::date d, c.open::float8 o, c.close::float8 cl
               FROM candles c JOIN securities s ON s.id = c.security_id
               WHERE c.interval='1d' AND c.quality <> 'SUSPECT' AND s.symbol = ANY(:s) AND s.exchange_mic IN ('ARCX','XNAS','XNYS')
               ORDER BY c.ts"""), {"s": syms}).all()
    df = pd.DataFrame(rows, columns=["sym", "d", "open", "close"])
    closes = df.pivot(index="d", columns="sym", values="close").sort_index()
    opens = df.pivot(index="d", columns="sym", values="open").sort_index()
    return closes, opens


def simulate(closes, opens, params=s3.Params(), equity0=881.51, fee=2.07, slip=0.0005) -> dict:
    dates = list(closes.index)
    month_end = {d for d, nxt in zip(dates, dates[1:] + [None]) if nxt is None or nxt.month != d.month}
    cash, pos = equity0, {}  # sym -> shares
    orders, fees_paid, curve, pending = 0, 0.0, [], None
    for i, d in enumerate(dates):
        if pending is not None:
            target = pending
            # sells first
            for sym in [s for s in pos if s not in target]:
                px = opens.at[d, sym] * (1 - slip)
                cash += pos.pop(sym) * px - fee
                orders += 1
                fees_paid += fee
            new = [s for s in target if s not in pos]
            if new:
                equity = cash + sum(q * opens.at[d, s] for s, q in pos.items())
                per = equity / len(target)
                for sym in new:
                    px = opens.at[d, sym] * (1 + slip)
                    budget = min(per, cash) - fee
                    q = math.floor(budget / px) if budget > 0 else 0
                    if q >= 1:
                        cash -= q * px + fee
                        pos[sym] = q
                        orders += 1
                        fees_paid += fee
            pending = None
        curve.append((d, cash + sum(q * closes.at[d, s] for s, q in pos.items())))
        if d in month_end:
            pending = s3.target_holdings(closes, i, params)
    eq = pd.Series(dict(curve))
    eq = eq[eq.index >= dates[params.trend_days]]  # measure from the first possible decision
    return _stats(eq, orders, fees_paid)


def buy_and_hold(closes, opens, sym, equity0=881.51, fee=2.07, start_idx=200) -> dict:
    d0 = closes.index[start_idx]
    px = opens.at[d0, sym]
    q = math.floor((equity0 - fee) / px)
    cash = equity0 - q * px - fee
    eq = (closes[sym].iloc[start_idx:] * q + cash)
    return _stats(eq, 1, fee)


def _stats(eq: pd.Series, orders: int, fees: float) -> dict:
    years = (eq.index[-1] - eq.index[0]).days / 365.25
    dd = float(((eq / eq.cummax()) - 1).min() * 100)
    yearly = eq.groupby([d.year for d in eq.index]).agg(["first", "last"])
    return {
        "start": str(eq.index[0]), "end": str(eq.index[-1]),
        "end_equity": round(float(eq.iloc[-1]), 2),
        "total_return_pct": round(float((eq.iloc[-1] / eq.iloc[0] - 1) * 100), 1),
        "cagr_pct": round(float(((eq.iloc[-1] / eq.iloc[0]) ** (1 / years) - 1) * 100), 1),
        "max_drawdown_pct": round(dd, 1),
        "orders": orders, "orders_per_year": round(orders / years, 1), "fees": round(fees, 2),
        "by_year_pct": {int(y): round(float((r["last"] / r["first"] - 1) * 100), 1) for y, r in yearly.iterrows()},
    }


def main() -> None:
    closes, opens = load_closes()
    out = {"strategy": s3.NAME, "params": s3.Params().as_dict(), "etfs": list(closes.columns),
           "rotation": simulate(closes, opens),
           "rotation_top1": simulate(closes, opens, s3.Params(top_n=1)),
           "buy_hold_SPY": buy_and_hold(closes, opens, "SPY"),
           "buy_hold_QQQ": buy_and_hold(closes, opens, "QQQ")}
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()


def timing(closes, opens, sym: str, equity0=881.51, fee=2.07, slip=0.0005, trend_days=200) -> dict:
    """Hold `sym` while it closes above its 200-day average at month end, else cash (pre-registered 2026-12-01)."""
    dates = list(closes.index)
    month_end = {d for d, nxt in zip(dates, dates[1:] + [None]) if nxt is None or nxt.month != d.month}
    cash, q, orders, curve, pending = equity0, 0, 0, [], None
    for i, d in enumerate(dates):
        if pending is not None:
            if pending and q == 0:
                px = opens.at[d, sym] * (1 + slip)
                q = math.floor((cash - fee) / px)
                cash -= q * px + fee
                orders += 1
            elif not pending and q > 0:
                cash += q * opens.at[d, sym] * (1 - slip) - fee
                q, orders = 0, orders + 1
            pending = None
        curve.append((d, cash + q * closes.at[d, sym]))
        if d in month_end and i >= trend_days:
            pending = bool(closes[sym].iloc[i] > closes[sym].iloc[i - trend_days + 1: i + 1].mean())
    eq = pd.Series(dict(curve))
    eq = eq[eq.index >= dates[trend_days]]
    return _stats(eq, orders, orders * fee)
