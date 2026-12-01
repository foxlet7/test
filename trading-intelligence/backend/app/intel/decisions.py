"""Deterministic investment decisions from the score, market view, timing and the portfolio.

No AI here: every decision is a rule over computed evidence, so it can be tested and audited.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from app.intel.scoring import MarketView

MAX_HOLDINGS = 5
MAX_POSITION_WEIGHT = 0.30
MAX_SECTOR_WEIGHT = 0.50
MAX_LOSS_PER_POSITION = 0.03  # loss if the thesis is invalidated, as a share of the portfolio
BETTER_THAN_HOLDING_BY = 8.0  # points a new idea must beat the weakest holding by


@dataclass
class Holding:
    symbol: str
    qty: float
    avg_cost: float
    value: float
    weight: float
    sector: str | None
    score: float | None = None


@dataclass
class PortfolioContext:
    total_value: float
    cash: float | None  # None when unknown (investor has not set it)
    holdings: dict[str, Holding] = field(default_factory=dict)
    returns: pd.DataFrame | None = None  # daily returns of held and candidate symbols (for correlation)

    def sector_weight(self, sector: str | None) -> float:
        return sum(h.weight for h in self.holdings.values() if sector and h.sector == sector)

    def weakest(self) -> Holding | None:
        scored = [h for h in self.holdings.values() if h.score is not None]
        return min(scored, key=lambda h: h.score) if scored else None


@dataclass
class Decision:
    symbol: str
    decision: str
    score: float
    held: bool
    reasons: list[str]
    risks: list[str]
    entry_low: float | None = None
    entry_high: float | None = None
    buy_now: bool = False
    accumulate: bool = False
    invalidation: float | None = None
    horizon: str = "about 1–3 months"
    target_weight: float = 0.0
    confidence: str = "Low"
    state_note: str | None = None  # for holdings: correction vs deterioration


def _confidence(row, calib: dict | None, decision: str) -> str:
    cov = float(row.get("coverage", 0))
    if cov >= 0.95 and calib and calib.get("validated"):
        return "High"
    return "Medium" if cov >= 0.7 else "Low"


def decide(row: pd.Series, mv: MarketView, pf: PortfolioContext, calib: dict | None = None) -> Decision:
    sym, score, price = row.name, float(row["score"]), float(row["price"])
    tech, risk = float(row["s_technical"]), float(row["s_risk"])
    held = sym in pf.holdings
    reasons, risks = [], []
    up_trend = price > row["sma200"] and row["sma50"] > row["sma200"]
    atr14, sma50 = float(row["atr14"]), float(row["sma50"])
    extended = float(row["ext_atr"]) > 4
    vol = float(row["vol60"])

    # ---------------- evidence summary (shared) ----------------
    if up_trend:
        reasons.append("the price has been rising steadily for months")
    elif price < row["sma200"]:
        risks.append("the price has been falling for months")
    f = row.get("s_fundamentals")
    if pd.notna(f):
        if f >= 65:
            reasons.append("a strong, profitable, growing company, at a fair price compared with others")
        elif f < 35:
            risks.append("the company's finances look weaker than most others")
        if pd.notna(row.get("f_quality")) and row["f_quality"] < 35 and pd.notna(row.get("f_value")) and row["f_value"] >= 50:
            risks.append("the stock looks cheap, but the business is weak, so it may be cheap for a good reason")
    if float(row["s_participation"]) >= 70:
        reasons.append("more people have been buying it than selling it lately")
    elif float(row["s_participation"]) < 30:
        risks.append("more people have been selling it than buying it lately")
    react = row.get("c_reaction")
    if react is not None and pd.notna(react):
        if react > 0.03:
            reasons.append(f"investors liked its latest results (it beat the market by {react:.0%} since)")
        elif react < -0.03:
            risks.append(f"investors disliked its latest results (it lagged the market by {-react:.0%} since)")
    if bool(row.get("event_risk")):
        risks.append("it reports results in the next ~10 days, and the price can jump or drop sharply then")
    if vol > 0.55:
        risks.append("its price swings a lot: big ups and downs are normal for it")
    if mv.score < 40:
        risks.append("the overall market is weak right now")

    inval = float(row["invalidation"])

    # ---------------- holdings: HOLD / REDUCE / SELL ----------------
    if held:
        h = pf.holdings[sym]
        gain = price / h.avg_cost - 1 if h.avg_cost else 0.0
        broken_trend = price < row["sma200"] and row["sma50"] < row["sma200"] and tech < 35
        if broken_trend and score < 45:
            dec, note = "SELL", "the reasons for owning it are gone, because its price has been falling for months and it now rates poorly against other stocks"
        elif pd.notna(f) and f < 20 and score < 40:
            dec, note = "SELL", "the company's finances have become much weaker than other companies'"
        elif h.weight > 0.40:
            dec, note = "REDUCE", f"it is {h.weight:.0%} of your money, which is too much in one stock"
        elif extended and gain > 0.25 and float(row["ext_atr"]) > 6:
            dec, note = "REDUCE", "it has jumped a lot, so consider selling part of it to lock in some profit"
        elif score < 42 and not up_trend:
            dec, note = "REDUCE", "it is getting weaker, so consider selling part of it and keep watching the rest"
        else:
            dec = "HOLD"
            if price < sma50 and price > row["sma200"]:
                note = "it dipped a little, but its long-term rise is intact; this looks like a normal dip"
            elif up_trend:
                note = "everything still looks fine"
            else:
                note = "nothing clearly wrong yet; I'm keeping an eye on it"
        d = Decision(sym, dec, score, True, reasons, risks, invalidation=round(inval, 2), state_note=note)
        d.confidence = _confidence(row, calib, dec)
        return d

    # ---------------- new opportunities ----------------
    if score < 40 or (price < row["sma200"] and tech < 30):
        dec = "AVOID"
    elif score >= 72 and tech >= 65 and risk >= 35 and mv.score >= 45:
        dec = "STRONG_BUY"
    elif score >= 64 and tech >= 55 and mv.score >= 35:
        dec = "BUY"
    elif score >= 56:
        dec = "WATCH"
    else:
        dec = "NO_TRADE"

    if dec in ("STRONG_BUY", "BUY"):
        if extended:
            dec = "WATCH"
            risks.append(f"it has risen too far too fast, so it's better to wait for a dip to about {sma50 + atr14:.2f}")
        if float(row.get("coverage", 1)) < 0.7 and dec == "STRONG_BUY":
            dec = "BUY"
        if bool(row.get("event_risk")) and dec == "STRONG_BUY":
            dec = "BUY"
        if mv.score < 30:
            dec = "WATCH"
            risks.append("the overall market is falling, so waiting is safer")
    if dec in ("STRONG_BUY", "BUY"):
        if len(pf.holdings) >= MAX_HOLDINGS:
            w = pf.weakest()
            if w is None or score < w.score + BETTER_THAN_HOLDING_BY:
                dec = "WATCH"
                risks.append("it isn't clearly better than the stocks you already own")
            else:
                reasons.append(f"it rates better than {w.symbol}, which you own")
        if pf.total_value and price > MAX_POSITION_WEIGHT * pf.total_value:
            dec = "WATCH"
            risks.append(f"one share ({price:,.0f}) costs more than I'd put into a single stock for your account "
                         f"(about {MAX_POSITION_WEIGHT * pf.total_value:,.0f})")
        sector = row.get("sector")
        if sector and pf.sector_weight(sector) >= MAX_SECTOR_WEIGHT:
            dec = "WATCH"
            risks.append(f"you already have {pf.sector_weight(sector):.0%} of your money in {sector} companies")
        if pf.returns is not None and sym in pf.returns:
            for hs in pf.holdings:
                if hs in pf.returns:
                    c = pf.returns[sym].corr(pf.returns[hs])
                    if pd.notna(c) and c > 0.85:
                        risks.append(f"it tends to move together with your {hs}, so it wouldn't spread your risk")
                        if dec == "STRONG_BUY":
                            dec = "BUY"

    d = Decision(sym, dec, score, False, reasons, risks, invalidation=round(inval, 2))
    if dec in ("STRONG_BUY", "BUY", "WATCH"):
        if extended:
            d.entry_low, d.entry_high = round(sma50 + atr14, 2), round(sma50 + 2 * atr14, 2)
        else:
            d.entry_low, d.entry_high = round(max(sma50, price - atr14), 2), round(price + 0.25 * atr14, 2)
        d.buy_now = dec in ("STRONG_BUY", "BUY") and d.entry_low <= price <= d.entry_high
        d.accumulate = vol > 0.45
        downside = max((price - inval) / price, 0.02)
        base = 0.25 if dec == "STRONG_BUY" else 0.20
        if vol > 0.5:
            base *= 0.6
        d.target_weight = round(min(base, MAX_POSITION_WEIGHT, MAX_LOSS_PER_POSITION / downside), 3)
    d.confidence = _confidence(row, calib, dec)
    return d
