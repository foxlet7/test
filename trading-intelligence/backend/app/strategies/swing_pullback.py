"""Strategy S1: buy a pullback inside an established uptrend (daily bars, long only).

Rules (decided at the close of day t, acted on at day t+1):
- Market filter: the benchmark (SPY for US) closes above its 200-day average.
- Uptrend: close > 50-day average > 200-day average, and the 50-day average is rising.
- Pullback: RSI(14) fell below `rsi_max` at least once in the last `pullback_days` days.
- Turn: today's close is above yesterday's high (buyers are back).
- Liquidity: 20-day average traded value above `min_dollar_volume`.
Entry:  next day's open, only if it is not more than `max_gap_pct` above today's close.
Stop:   below the lowest low of the last 5 days, at least 1 x ATR(14) below the entry.
Target: entry + `target_r` x (entry - stop).
Exit:   stop, target, close below the 50-day average, or after `max_hold` days.
Parameters are fixed before testing. They are deliberately not optimised on the test data.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import pandas as pd

from app.analytics.indicators import atr, relative_volume, rsi, sma

NAME = "S1_swing_pullback"
VERSION = 1


@dataclass(frozen=True)
class Params:
    rsi_max: float = 45.0
    pullback_days: int = 5
    target_r: float = 2.0
    max_hold: int = 15
    max_gap_pct: float = 2.0
    stop_atr_min: float = 1.0
    stop_buffer_atr: float = 0.25
    min_dollar_volume: float = 20_000_000.0

    def as_dict(self) -> dict:
        return asdict(self)


def prepare(df: pd.DataFrame, params: "Params | None" = None) -> pd.DataFrame:
    """df: index = session date, columns open/high/low/close/volume (floats)."""
    out = df.copy()
    out["sma50"] = sma(out["close"], 50)
    out["sma200"] = sma(out["close"], 200)
    out["rsi14"] = rsi(out["close"], 14)
    out["atr14"] = atr(out, 14)
    out["rvol"] = relative_volume(out["volume"], 20)
    out["dollar_vol20"] = (out["close"] * out["volume"]).rolling(20, min_periods=20).mean()
    out["low5"] = out["low"].rolling(5, min_periods=5).min()
    return out


def market_ok(bench: pd.DataFrame) -> pd.Series:
    """True on days when the benchmark is above its 200-day average."""
    return bench["close"] > sma(bench["close"], 200)


def setups(p: pd.DataFrame, regime: pd.Series, params: Params) -> pd.DataFrame:
    """Rows (dates) where the setup is complete at the close. Adds planned stop distance and a score."""
    rising = p["sma50"] > p["sma50"].shift(20)
    uptrend = (p["close"] > p["sma50"]) & (p["sma50"] > p["sma200"]) & rising
    pulled_back = (p["rsi14"] < params.rsi_max).rolling(params.pullback_days, min_periods=1).max().astype(bool)
    turn = p["close"] > p["high"].shift(1)
    liquid = p["dollar_vol20"] >= params.min_dollar_volume
    reg = regime.reindex(p.index).fillna(False).astype(bool)
    ok = uptrend & pulled_back & turn & liquid & reg & p["atr14"].notna()
    s = p.loc[ok, ["close", "atr14", "low5", "rsi14", "sma50"]].copy()
    # Lower RSI in a strong trend = deeper pullback; used only to rank when slots are limited.
    s["score"] = -s["rsi14"]
    return s


def plan_levels(entry: float, low5: float, atr14: float, params: Params) -> tuple[float, float]:
    """(stop, target) for a fill at `entry`."""
    stop = min(low5 - params.stop_buffer_atr * atr14, entry - params.stop_atr_min * atr14)
    target = entry + params.target_r * (entry - stop)
    return stop, target


# ---- interface used by the backtest engine and the live signal generator ----
def initial_levels(entry: float, row, params: Params) -> tuple[float, float]:
    return plan_levels(entry, row["low5"], row["atr14"], params)


def update(pos: dict, bar, params: Params) -> str | None:
    """Called at each close while holding. Returns an exit reason (exit at the close) or None."""
    if bar["close"] < bar["sma50"]:
        return "trend broken"
    if pos["held"] >= params.max_hold:
        return "time"
    return None
