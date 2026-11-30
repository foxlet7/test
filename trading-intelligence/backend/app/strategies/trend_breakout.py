"""Strategy S2: slow trend following on new highs (daily bars, long only).

Designed for an account where each order costs about 2.07 USD: few trades, held for weeks or
months, so that winning trades are large compared with the fees.

Rules (decided at the close of day t, acted on at day t+1):
- Market filter: the benchmark (SPY for US) closes above its 200-day average.
- Strength: today's close is the highest close of the last 100 sessions, close > 50-day
  average > 200-day average.
- Liquidity: 20-day average traded value above `min_dollar_volume`.
Entry:  next day's open, only if it is not more than `max_gap_pct` above today's close.
Stop:   entry - `atr_mult` x ATR(14), then trailing: highest close since entry - `atr_mult` x ATR.
        The stop only moves up.
Exit:   the stop is touched, or `max_hold` sessions have passed. No fixed target: winners run.
Parameters were fixed before the first test (pre-registered on 2026-11-30) and are not tuned.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import pandas as pd

from app.analytics.indicators import atr, sma

NAME = "S2_trend_breakout"
VERSION = 1


@dataclass(frozen=True)
class Params:
    breakout_days: int = 100
    atr_mult: float = 3.0
    max_hold: int = 250
    max_gap_pct: float = 2.0
    min_dollar_volume: float = 20_000_000.0

    def as_dict(self) -> dict:
        return asdict(self)


def prepare(df: pd.DataFrame, params: Params = Params()) -> pd.DataFrame:
    out = df.copy()
    out["sma50"] = sma(out["close"], 50)
    out["sma200"] = sma(out["close"], 200)
    out["atr14"] = atr(out, 14)
    out["hh"] = out["close"].rolling(params.breakout_days, min_periods=params.breakout_days).max()
    out["dollar_vol20"] = (out["close"] * out["volume"]).rolling(20, min_periods=20).mean()
    out["ret126"] = out["close"] / out["close"].shift(126) - 1
    return out


def setups(p: pd.DataFrame, regime: pd.Series, params: Params) -> pd.DataFrame:
    reg = regime.reindex(p.index).fillna(False).astype(bool)
    ok = (
        (p["close"] >= p["hh"])
        & (p["close"] > p["sma50"])
        & (p["sma50"] > p["sma200"])
        & (p["dollar_vol20"] >= params.min_dollar_volume)
        & reg
        & p["atr14"].notna()
    )
    s = p.loc[ok, ["close", "atr14", "ret126"]].copy()
    s["score"] = s["ret126"].fillna(0)  # strongest 6-month performers first when slots are limited
    return s


def initial_levels(entry: float, row, params: Params) -> tuple[float, float]:
    return entry - params.atr_mult * row["atr14"], float("inf")


def update(pos: dict, bar, params: Params) -> str | None:
    pos["hi"] = max(pos.get("hi", pos["entry"]), bar["close"])
    pos["stop"] = max(pos["stop"], pos["hi"] - params.atr_mult * bar["atr14"])
    if pos["held"] >= params.max_hold:
        return "time"
    return None
