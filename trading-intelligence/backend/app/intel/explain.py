"""Telegram texts for investment decisions. Built only from computed evidence (no invented facts)."""

from __future__ import annotations

import html

from app.intel.decisions import Decision
from app.intel.scoring import MarketView

LABEL = {"STRONG_BUY": "🟢 STRONG BUY", "BUY": "🟢 BUY", "WATCH": "👀 WATCH", "HOLD": "✅ HOLD",
         "REDUCE": "🟠 REDUCE", "SELL": "🔴 SELL", "AVOID": "⛔ AVOID", "NO_TRADE": "⏸ NO TRADE"}
DIM_NAMES = {"s_market": "Market & sector", "s_fundamentals": "Business & value", "s_technical": "Price trend",
             "s_participation": "Volume", "s_catalysts": "Catalysts", "s_risk": "Risk"}


def _f(x, d=2):
    return "—" if x is None else f"{x:,.{d}f}"


def expected_text(score: float, calib: dict | None) -> str:
    if not calib or not calib.get("buckets"):
        return "Expected return: not calibrated yet."
    for label, lo, hi in (("<45", 0, 45), ("45–55", 45, 55), ("55–65", 55, 65), ("65–72", 65, 72), ("72+", 72, 101)):
        if lo <= score < hi and label in calib["buckets"]:
            b = calib["buckets"][label]
            note = "" if calib.get("validated") else " (in testing, scores did NOT reliably predict returns, so treat as context)"
            return (f"Historically, scores {label}: median {b['median_3m']:+.1%} over ~3 months, middle half "
                    f"{b['p25_3m']:+.1%} to {b['p75_3m']:+.1%}, up {b['hit_rate']:.0%} of the time{note}.")
    return "Expected return: no history for this score range."


def components_line(row) -> str:
    parts = []
    for k, name in DIM_NAMES.items():
        v = row.get(k)
        parts.append(f"{name} {v:.0f}" if v is not None and v == v else f"{name} n/a")
    return " · ".join(parts)


def decision_text(d: Decision, row, mv: MarketView, market: str, cur: str, calib: dict | None,
                  portfolio_value: float | None, fee_round_trip: float | None) -> str:
    sym, name = html.escape(d.symbol), html.escape(str(row.get("name") or d.symbol))
    flag = "🇺🇸 US" if market == "US" else "🇸🇦 Saudi"
    price = float(row["price"])
    lines = [f"<b>{LABEL[d.decision]}: {name} ({sym})</b>",
             f"{flag} · price {_f(price)} {cur} (close {row['price_date']}) · score <b>{d.score:.0f}/100</b> · confidence {d.confidence}",
             components_line(row)]
    if d.decision in ("STRONG_BUY", "BUY", "WATCH"):
        if d.decision == "WATCH":
            lines.append(f"👀 Not a buy yet: {html.escape((d.risks or ['conditions not strong enough'])[-1])}. "
                         f"Entry zone if it upgrades: {_f(d.entry_low)}–{_f(d.entry_high)}")
        elif d.buy_now:
            lines.append(f"➡️ Entry: buy now within <b>{_f(d.entry_low)}–{_f(d.entry_high)}</b>")
        else:
            lines.append(f"⏳ Preferred entry: <b>{_f(d.entry_low)}–{_f(d.entry_high)}</b>. Wait for the price to come back into this range")
        if d.accumulate:
            lines.append("Volatile stock: consider buying in 2–3 parts.")
        lines.append(f"🛑 Thesis invalidated below <b>{_f(d.invalidation)}</b> ({(d.invalidation / price - 1):+.1%})")
        lines.append(f"🕒 Horizon: {d.horizon}")
        lines.append("📈 " + expected_text(d.score, calib))
        if portfolio_value and d.target_weight:
            cap = d.target_weight * portfolio_value
            shares = int(cap // price)
            loss = shares * (price - d.invalidation) if d.invalidation else None
            lines.append(f"📦 Suggested size: {d.target_weight:.0%} of the portfolio ≈ {shares} shares ({_f(shares * price)} {cur})"
                         + (f", loss if invalidated ≈ {_f(loss)} {cur}" if loss else ""))
            if fee_round_trip and shares * price > 0 and fee_round_trip / (shares * price) > 0.01:
                lines.append(f"💸 Costs ≈ {_f(fee_round_trip)} {cur} round trip ({fee_round_trip / (shares * price):.1%} of the position)")
    elif d.held:
        lines.append(f"Status: {html.escape(d.state_note or '')}")
        if d.invalidation:
            lines.append(f"Thesis invalidated below {_f(d.invalidation)} ({(d.invalidation / price - 1):+.1%})")
    if d.reasons:
        lines.append("\n<b>Why:</b> " + "; ".join(html.escape(r) for r in d.reasons[:5]) + ".")
    if d.risks:
        lines.append("<b>Risks:</b> " + "; ".join(html.escape(r) for r in d.risks[:5]) + ".")
    lines.append(f"Market: {html.escape(mv.regime)} ({mv.score:.0f}/100).")
    if d.decision in ("SELL", "REDUCE"):
        lines.append("If you act in Al Rajhi, then record it with /sold.")
    lines.append("<i>Analysis, not a guarantee. You decide and execute.</i>")
    return "\n".join(lines)


def brief_text(market: str, session, mv: MarketView, ranked: list[tuple], holdings: list[tuple], changes: int) -> str:
    flag = "🇺🇸 US" if market == "US" else "🇸🇦 Saudi"
    lines = [f"<b>{flag} investment brief · {session:%a %d %b}</b>",
             f"Market: <b>{html.escape(mv.regime)}</b> ({mv.score:.0f}/100). " + "; ".join(html.escape(n) for n in mv.notes) + "."]
    if holdings:
        lines.append("\n<b>Your holdings</b>")
        for sym, dec, score, note in holdings:
            lines.append(f"{LABEL[dec]} {html.escape(sym)} ({score:.0f}): {html.escape(note or '')}")
    lines.append("\n<b>Best opportunities now</b>")
    if not ranked:
        lines.append("None strong enough: ⏸ NO TRADE. Waiting is a valid decision.")
    for sym, dec, score, why in ranked[:5]:
        lines.append(f"{LABEL[dec]} {html.escape(sym)} ({score:.0f}): {html.escape(why)}")
    lines.append("\n" + ("New decisions were sent separately." if changes else "No change requiring action today."))
    lines.append("Details: /analyze SYMBOL")
    return "\n".join(lines)
