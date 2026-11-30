"""Event-driven daily backtest of a long-only swing strategy on a small cash account.

Fill rules (conservative):
- Decisions use the close of day t. Entries fill at the open of day t+1 (+ slippage).
- If the open gaps through the stop, the exit fills at the open, not at the stop.
- If the stop and the target are both touched on the same day, the stop is assumed to come first.
- Fees on every order: max(fee_min, fee_per_share x shares). Slippage on market fills.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from datetime import date

import numpy as np
import pandas as pd

from app.strategies import swing_pullback as s1


@dataclass(frozen=True)
class Account:
    start_equity: float = 5000 / 3.75  # USD
    risk_pct: float = 0.005
    max_positions: int = 2
    max_notional_pct: float = 0.5
    fee_min: float = 2.0
    fee_per_share: float = 0.01
    slippage_pct: float = 0.0005
    fee_pct: float = 0.0  # percentage of order value (Saudi brokers charge this way)

    def fee(self, qty: int, price: float = 0.0) -> float:
        if qty <= 0:
            return 0.0
        return max(self.fee_min, self.fee_per_share * qty, self.fee_pct * qty * price)


@dataclass
class Trade:
    symbol: str
    entry_date: date
    exit_date: date
    qty: int
    entry: float
    stop: float
    exit: float
    fees: float
    reason: str

    @property
    def risk_usd(self) -> float:
        return (self.entry - self.stop) * self.qty

    @property
    def pnl_gross(self) -> float:
        return (self.exit - self.entry) * self.qty

    @property
    def pnl_net(self) -> float:
        return self.pnl_gross - self.fees

    @property
    def r_gross(self) -> float:
        return self.pnl_gross / self.risk_usd if self.risk_usd else 0.0

    @property
    def r_net(self) -> float:
        return self.pnl_net / self.risk_usd if self.risk_usd else 0.0


@dataclass
class Result:
    trades: list[Trade] = field(default_factory=list)
    equity: pd.Series | None = None
    skipped_too_small: int = 0
    skipped_gap: int = 0
    skipped_no_slot: int = 0


def _exit_check(bar, stop: float, target: float, slip: float, first_day: bool) -> tuple[float, str] | None:
    o, h, lo = bar["open"], bar["high"], bar["low"]
    if not first_day and o <= stop:
        return o * (1 - slip), "stop (gap)"
    if lo <= stop:
        return stop * (1 - slip), "stop"
    if not first_day and o >= target:
        return o, "target (gap)"
    if h >= target:
        return target, "target"
    return None


def run(
    data: dict[str, pd.DataFrame],
    regime: pd.Series,
    params=None,
    acct: Account = Account(),
    start: date | None = None,
    end: date | None = None,
    strategy=s1,
) -> Result:
    params = params or strategy.Params()
    prepared = {sym: strategy.prepare(df, params) for sym, df in data.items()}
    setups = {sym: strategy.setups(p, regime, params) for sym, p in prepared.items()}
    days = sorted(set().union(*[set(p.index) for p in prepared.values()]))
    days = [d for d in days if (start is None or d >= start) and (end is None or d <= end)]

    res = Result()
    cash = acct.start_equity
    open_pos: dict[str, dict] = {}
    pending: list[tuple[float, str, pd.Series]] = []
    last_close: dict[str, float] = {}
    curve = []

    for d in days:
        # 1) entries decided yesterday, filled at today's open
        for _, sym, st in sorted(pending, key=lambda x: -x[0]):
            p = prepared[sym]
            if d not in p.index or sym in open_pos:
                continue
            if len(open_pos) >= acct.max_positions:
                res.skipped_no_slot += 1
                continue
            bar = p.loc[d]
            if bar["open"] > st["close"] * (1 + params.max_gap_pct / 100):
                res.skipped_gap += 1
                continue
            entry = bar["open"] * (1 + acct.slippage_pct)
            stop, target = strategy.initial_levels(entry, st, params)
            if not (stop < entry):
                continue
            equity = cash + sum(v["qty"] * last_close.get(k, v["entry"]) for k, v in open_pos.items())
            qty = math.floor(equity * acct.risk_pct / (entry - stop))
            qty = min(qty, math.floor(equity * acct.max_notional_pct / entry))
            fee_in = acct.fee(qty, entry)
            while qty > 0 and qty * entry + fee_in > cash:
                qty -= 1
                fee_in = acct.fee(qty, entry)
            if qty < 1:
                res.skipped_too_small += 1
                continue
            cash -= qty * entry + fee_in
            pos = {"qty": qty, "entry": entry, "stop": stop, "stop0": stop, "target": target, "entry_date": d,
                   "held": 0, "fees": fee_in}
            hit = _exit_check(bar, stop, target, acct.slippage_pct, first_day=True)
            if hit:
                px, why = hit
                fee_out = acct.fee(qty, px)
                cash += qty * px - fee_out
                res.trades.append(Trade(sym, d, d, qty, entry, stop, px, fee_in + fee_out, why))
            else:
                open_pos[sym] = pos
        pending = []

        # 2) manage open positions with today's bar
        for sym in list(open_pos):
            p = prepared[sym]
            pos = open_pos[sym]
            if d not in p.index or d == pos["entry_date"]:
                continue
            bar = p.loc[d]
            pos["held"] += 1
            hit = _exit_check(bar, pos["stop"], pos["target"], acct.slippage_pct, first_day=False)
            if hit is None:
                why = strategy.update(pos, bar, params)  # may also move the stop for tomorrow
                if why:
                    hit = (bar["close"] * (1 - acct.slippage_pct), why)
            if hit:
                px, why = hit
                fee_out = acct.fee(pos["qty"], px)
                cash += pos["qty"] * px - fee_out
                res.trades.append(
                    Trade(sym, pos["entry_date"], d, pos["qty"], pos["entry"], pos["stop0"], px, pos["fees"] + fee_out, why)
                )
                del open_pos[sym]

        # 3) mark to market
        for sym, p in prepared.items():
            if d in p.index:
                last_close[sym] = p.at[d, "close"]
        curve.append((d, cash + sum(v["qty"] * last_close[k] for k, v in open_pos.items())))

        # 4) tonight's setups -> tomorrow's orders
        for sym, st in setups.items():
            if d in st.index and sym not in open_pos:
                row = st.loc[d]
                pending.append((row["score"], sym, row))

    res.equity = pd.Series(dict(curve)).sort_index()
    return res


def edge_trades(data: dict[str, pd.DataFrame], regime: pd.Series, params=None,
                start: date | None = None, end: date | None = None, strategy=s1) -> list[float]:
    """R multiple of every setup taken independently (no account limits, no fees): the raw edge."""
    params = params or strategy.Params()
    out = []
    for sym, df in data.items():
        p = strategy.prepare(df, params)
        st = strategy.setups(p, regime, params)
        n = len(p)
        where = {d: i for i, d in enumerate(p.index)}
        for d, row in st.iterrows():
            if (start and d < start) or (end and d > end):
                continue
            i = where[d]
            if i + 1 >= n:
                continue
            nb = p.iloc[i + 1]
            if nb["open"] > row["close"] * (1 + params.max_gap_pct / 100):
                continue
            entry = nb["open"]
            stop, target = strategy.initial_levels(entry, row, params)
            risk = entry - stop
            if risk <= 0:
                continue
            pos = {"entry": entry, "stop": stop, "target": target, "held": 0}
            exit_px = None
            for k in range(i + 1, n):
                bar = p.iloc[k]
                first = k == i + 1
                if not first:
                    pos["held"] += 1
                hit = _exit_check(bar, pos["stop"], pos["target"], 0.0, first_day=first)
                if hit:
                    exit_px = hit[0]
                    break
                if not first and strategy.update(pos, bar, params):
                    exit_px = bar["close"]
                    break
            if exit_px is not None:
                out.append((exit_px - entry) / risk)
    return out


def metrics(trades: list[Trade], equity: pd.Series | None, start_equity: float) -> dict:
    if not trades:
        return {"trades": 0}
    pnl = np.array([t.pnl_net for t in trades])
    wins, losses = pnl[pnl > 0], pnl[pnl <= 0]
    m = {
        "trades": len(trades),
        "win_rate_pct": round(100 * len(wins) / len(trades), 1),
        "avg_r_gross": round(float(np.mean([t.r_gross for t in trades])), 3),
        "avg_r_net": round(float(np.mean([t.r_net for t in trades])), 3),
        "profit_factor": round(float(wins.sum() / -losses.sum()), 2) if losses.sum() < 0 else None,
        "net_pnl_usd": round(float(pnl.sum()), 2),
        "fees_usd": round(sum(t.fees for t in trades), 2),
        "gross_pnl_usd": round(sum(t.pnl_gross for t in trades), 2),
        "avg_qty": round(float(np.mean([t.qty for t in trades])), 1),
    }
    if equity is not None and len(equity):
        peak = equity.cummax()
        m["max_drawdown_pct"] = round(float(((equity / peak) - 1).min() * 100), 1)
        m["end_equity_usd"] = round(float(equity.iloc[-1]), 2)
        m["total_return_pct"] = round(float((equity.iloc[-1] / start_equity - 1) * 100), 1)
        years = max((equity.index[-1] - equity.index[0]).days / 365.25, 1e-9)
        m["cagr_pct"] = round(float(((equity.iloc[-1] / start_equity) ** (1 / years) - 1) * 100), 1)
    return m


def r_summary(rs: list[float]) -> dict:
    if not rs:
        return {"setups": 0}
    a = np.array(rs)
    se = a.std(ddof=1) / math.sqrt(len(a)) if len(a) > 1 else float("nan")
    return {
        "setups": len(a),
        "win_rate_pct": round(100 * float((a > 0).mean()), 1),
        "avg_r": round(float(a.mean()), 3),
        "avg_r_95ci": [round(float(a.mean() - 1.96 * se), 3), round(float(a.mean() + 1.96 * se), 3)],
    }


def account_dict(a: Account) -> dict:
    return asdict(a)
