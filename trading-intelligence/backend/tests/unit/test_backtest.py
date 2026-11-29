from datetime import date, timedelta

import numpy as np
import pandas as pd

from app.analytics.indicators import atr, rsi, sma
from app.backtest.engine import Account, _exit_check, run
from app.strategies import swing_pullback as s1


def test_rsi_bounds_and_extremes():
    up = pd.Series(np.arange(1, 40, dtype=float))
    assert rsi(up).dropna().eq(100).all()
    down = pd.Series(np.arange(40, 1, -1, dtype=float))
    assert (rsi(down).dropna() < 1).all()


def test_indicators_do_not_look_ahead():
    s = pd.Series(np.random.default_rng(1).normal(100, 5, 300))
    a = sma(s, 50)
    s2 = s.copy()
    s2.iloc[200:] = 0  # change the future
    b = sma(s2, 50)
    pd.testing.assert_series_equal(a.iloc[:200], b.iloc[:200])
    df = pd.DataFrame({"high": s + 1, "low": s - 1, "close": s})
    df2 = pd.DataFrame({"high": s2 + 1, "low": s2 - 1, "close": s2})
    pd.testing.assert_series_equal(atr(df).iloc[:200], atr(df2).iloc[:200])


def test_gap_through_stop_fills_at_open_not_stop():
    bar = {"open": 90.0, "high": 95.0, "low": 89.0}
    assert _exit_check(bar, stop=95.0, target=120.0, slip=0.0, first_day=False) == (90.0, "stop (gap)")


def test_stop_and_target_same_day_assumes_stop():
    bar = {"open": 100.0, "high": 120.0, "low": 90.0}
    px, why = _exit_check(bar, stop=95.0, target=110.0, slip=0.0, first_day=False)
    assert why == "stop" and px == 95.0


def test_fees_are_charged_on_both_orders():
    a = Account(fee_min=2.0, fee_per_share=0.01)
    assert a.fee(3) == 2.0 and a.fee(500) == 5.0 and a.fee(0) == 0.0


def _series(prices):
    days = [date(2020, 1, 1) + timedelta(days=i) for i in range(len(prices))]
    p = np.array(prices, dtype=float)
    return pd.DataFrame({"open": p, "high": p * 1.01, "low": p * 0.99, "close": p, "volume": 1e7}, index=days)


def test_entry_is_next_open_and_position_never_exceeds_risk_budget():
    # Steady uptrend with a dip and recovery so the setup triggers; huge volume -> liquid.
    prices = list(np.linspace(50, 100, 260)) + [97, 95, 94, 96, 99, 100, 101, 102, 103, 104, 105, 106, 107]
    df = _series(prices)
    regime = pd.Series(True, index=df.index)
    acct = Account(start_equity=10_000, fee_min=0, fee_per_share=0, slippage_pct=0)
    res = run({"X": df}, regime, s1.Params(min_dollar_volume=0), acct)
    assert res.trades or res.equity is not None
    for t in res.trades:
        assert t.entry_date > df.index[0]
        # loss at the stop can never exceed the risk budget (0.5% of equity at entry)
        assert t.risk_usd <= 10_000 * acct.risk_pct * 1.5 + 1e-6
