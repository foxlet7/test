"""Strategy S3: monthly momentum rotation between US ETFs (very few trades).

Designed for a small account with a fixed fee per order: decisions only once a month, and only
the holdings that change are traded. Pre-registered on 2026-12-01 before the first test.

At the last session of each month (close):
- Risk-on if SPY closes above its 200-day average. Then hold the `top_n` equity ETFs with the
  highest 6-month (126-session) return, as long as that return is positive.
- Risk-off otherwise. Then hold the better of TLT (bonds) and GLD (gold) if its 6-month return
  is positive, else cash.
- Orders execute at the next session's open. Equal money per holding, whole shares only.
A position that stays in the selection is not touched (no rebalancing trades).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

NAME = "S3_etf_rotation"
VERSION = 1

EQUITY_ETFS = ["SPY", "QQQ", "IWM", "DIA", "XLK", "XLF", "XLE", "XLV", "XLY", "XLP", "XLI", "XLU", "XLB", "EFA", "EEM"]
DEFENSIVE_ETFS = ["TLT", "GLD"]


@dataclass(frozen=True)
class Params:
    top_n: int = 2
    lookback: int = 126
    trend_days: int = 200

    def as_dict(self) -> dict:
        return asdict(self)


def target_holdings(closes, i: int, params: Params) -> list[str]:
    """closes: DataFrame (dates x symbols). Decision at row i using data up to row i only."""
    spy = closes["SPY"].iloc[: i + 1]
    if len(spy.dropna()) < params.trend_days:
        return []
    window = closes.iloc[: i + 1]
    ret = window.iloc[-1] / window.iloc[-1 - params.lookback] - 1 if i >= params.lookback else None
    if ret is None:
        return []
    risk_on = spy.iloc[-1] > spy.iloc[-params.trend_days:].mean()
    if risk_on:
        r = ret[[s for s in EQUITY_ETFS if s in ret.index]].dropna()
        r = r[r > 0].sort_values(ascending=False)
        return list(r.index[: params.top_n])
    r = ret[[s for s in DEFENSIVE_ETFS if s in ret.index]].dropna()
    r = r[r > 0].sort_values(ascending=False)
    return list(r.index[:1])
