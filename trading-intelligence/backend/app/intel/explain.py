"""Telegram texts for investment decisions, written for a non-expert.

Built only from computed evidence (no invented facts). No financial jargon: plain words for what
the investor should do and why.
"""

from __future__ import annotations

import html

from app.intel.decisions import Decision
from app.intel.scoring import MarketView

LABEL = {"STRONG_BUY": "🟢 Strong buy idea", "BUY": "🟢 Buy idea", "WATCH": "👀 Worth watching (don't buy yet)",
         "HOLD": "✅ Keep it", "REDUCE": "🟠 Sell part of it", "SELL": "🔴 Sell it", "AVOID": "⛔ Stay away",
         "NO_TRADE": "⏸ Nothing to do"}
SHORT = {"STRONG_BUY": "🟢 Strong buy", "BUY": "🟢 Buy", "WATCH": "👀 Watch", "HOLD": "✅ Keep",
         "REDUCE": "🟠 Sell part", "SELL": "🔴 Sell", "AVOID": "⛔ Avoid", "NO_TRADE": "⏸ Nothing"}

RELIABILITY = {
    "High": "High",
    "Medium": "Medium. This rating system hasn't yet proven it picks winners, so use it as a second opinion",
    "Low": "Low. Some information is missing for this stock, and the rating system hasn't yet proven it picks winners",
}


# Common names for Saudi stocks (English, Arabic), as investors know them.
SAUDI_NAMES = {
    "2222": "Saudi Aramco (أرامكو)", "1120": "Al Rajhi Bank (الراجحي)", "1180": "SNB (الأهلي)",
    "2010": "SABIC (سابك)", "7010": "STC (اس تي سي)", "1150": "Alinma Bank (الإنماء)",
    "1060": "Saudi Awwal Bank (ساب)", "1010": "Riyad Bank (بنك الرياض)", "2280": "Almarai (المراعي)",
    "4190": "Jarir (جرير)", "1211": "Ma'aden (معادن)", "2082": "ACWA Power (أكوا باور)",
    "4013": "Dr. Sulaiman Al Habib (سليمان الحبيب)", "7203": "Elm (علم)", "2020": "SABIC Agri-Nutrients (سابك للمغذيات)",
    "1140": "Bank Albilad (البلاد)", "5110": "Saudi Electricity (الكهرباء)", "4280": "Kingdom Holding (المملكة)",
    "2380": "Petro Rabigh (بترو رابغ)", "4030": "Bahri (البحري)",
}
_SUFFIXES = (", Inc.", " Inc.", ", Inc", " Corporation", " Corp.", " Company", " Incorporated", " plc", " PLC",
             " N.V.", " S.A.", " Ltd.", " Limited", " Holdings", " Group", " & Co.", " Co.")


def display_name(symbol: str, name: str | None) -> str:
    """Short, familiar company name followed by the code, e.g. "Saudi Aramco (أرامكو) · 2222"."""
    if symbol in SAUDI_NAMES:
        return f"{SAUDI_NAMES[symbol]} · {symbol}"
    n = (name or symbol).strip()
    for suf in _SUFFIXES:
        if n.endswith(suf):
            n = n[: -len(suf)].rstrip(",")
    n = n.replace("The ", "", 1) if n.startswith("The ") else n
    return f"{n} ({symbol})" if n and n != symbol else symbol


def _f(x, d=2):
    return "—" if x is None else f"{x:,.{d}f}"


def level(v, low_is_good: bool = False) -> str:
    """Plain word for a 0–100 strength."""
    if v is None or v != v:
        return "no data"
    if low_is_good:  # for risk: a high safety score means low risk
        return "low" if v >= 65 else "medium" if v >= 40 else "high"
    return "very strong" if v >= 80 else "strong" if v >= 65 else "OK" if v >= 45 else "weak" if v >= 30 else "very weak"


def checklist(row) -> str:
    items = [
        ("🏢 The company", row.get("s_fundamentals")),
        ("📈 Price trend", row.get("s_technical")),
        ("👥 Buyers vs sellers", row.get("s_participation")),
        ("📰 Recent news/results", row.get("s_catalysts")),
        ("🌍 Market & industry", row.get("s_market")),
    ]
    lines = [f"{name}: {level(v)}" for name, v in items if v is not None and v == v]
    lines.append(f"⚠️ Risk: {level(row.get('s_risk'), low_is_good=True)}")
    return "\n".join(lines)


def expected_text(score: float, calib: dict | None) -> str:
    if not calib or not calib.get("buckets"):
        return "No past results to compare with yet."
    for label, lo, hi in (("<45", 0, 45), ("45–55", 45, 55), ("55–65", 55, 65), ("65–72", 65, 72), ("72+", 72, 101)):
        if lo <= score < hi and label in calib["buckets"]:
            b = calib["buckets"][label]
            return (f"In the past, stocks rated like this usually moved between {b['p25_3m']:+.0%} and {b['p75_3m']:+.0%} "
                    f"over 3 months (typical: {b['median_3m']:+.0%}). A rough guide, not a promise.")
    return "No past results to compare with yet."


def market_line(mv: MarketView) -> str:
    return f"🌍 Overall market: <b>{html.escape(mv.regime)}</b> ({'; '.join(html.escape(n) for n in mv.notes)})."


def decision_text(d: Decision, row, mv: MarketView, market: str, cur: str, calib: dict | None,
                  portfolio_value: float | None, fee_round_trip: float | None, holding=None) -> str:
    sym = html.escape(d.symbol)
    flag = "🇺🇸" if market == "US" else "🇸🇦"
    price = float(row["price"])
    lines = [f"<b>{LABEL[d.decision]}: {html.escape(display_name(d.symbol, row.get('name')))}</b> {flag}",
             f"Price: {_f(price)} {cur} · Rating: <b>{d.score:.0f}/100</b> (compared with the other stocks today)", ""]

    if d.decision in ("STRONG_BUY", "BUY", "WATCH"):
        lines.append("<b>What to do</b>")
        if d.decision == "WATCH":
            lines.append(f"Don't buy yet. Reason: {html.escape((d.risks or ['the signs are not strong enough yet'])[-1])}.")
            lines.append(f"I'll tell you if it becomes a buy. A good buying price would be {_f(d.entry_low)}–{_f(d.entry_high)}.")
        elif d.buy_now:
            lines.append(f"➡️ Buy now. A good price is between <b>{_f(d.entry_low)} and {_f(d.entry_high)}</b>.")
        else:
            lines.append(f"⏳ Wait until the price comes down to <b>{_f(d.entry_low)}–{_f(d.entry_high)}</b>, then buy.")
        if d.accumulate:
            lines.append("Its price swings a lot, so consider buying in 2–3 smaller steps instead of all at once.")
        if d.invalidation:
            lines.append(f"🛑 <b>Sell if it falls below {_f(d.invalidation)}</b> ({(d.invalidation / price - 1):+.0%} from today). "
                         "That would mean this idea was wrong.")
        lines.append(f"🕒 Plan to hold it for {d.horizon}. I check it every day and will tell you if anything changes.")
        if portfolio_value and d.target_weight and d.decision != "WATCH":
            amount = d.target_weight * portfolio_value
            shares = int(amount // price)
            if shares >= 1:
                loss = shares * (price - d.invalidation) if d.invalidation else None
                lines.append(f"📦 Suggested amount: <b>{shares} share{'s' if shares != 1 else ''} ≈ {_f(shares * price)} {cur}</b> "
                             f"(about {d.target_weight:.0%} of your money)."
                             + (f" If it hits the sell level, you'd lose about {_f(loss)} {cur}." if loss else ""))
                if fee_round_trip and fee_round_trip / (shares * price) > 0.01:
                    lines.append(f"💸 Fees to buy and later sell: about {_f(fee_round_trip)} {cur} "
                                 f"({fee_round_trip / (shares * price):.1%} of the amount).")
            else:
                lines.append(f"📦 One share costs more than the suggested amount for your account size.")
        lines.append("📊 " + expected_text(d.score, calib))
    elif d.held:
        h = holding
        if h is not None:
            gain = price / h.avg_cost - 1 if h.avg_cost else 0
            lines.append(f"You own {h.qty:g} share{'s' if h.qty != 1 else ''}, bought at {_f(h.avg_cost)}: "
                         f"you're {'up' if gain >= 0 else 'down'} {abs(gain):.1%} ({'+' if gain >= 0 else '−'}"
                         f"{_f(abs(h.qty * (price - h.avg_cost)))} {cur}).")
        lines.append(f"\n<b>What to do</b>\n{SHORT[d.decision]}. Why: {html.escape(d.state_note or '')}.")
        if d.decision in ("SELL", "REDUCE") and h is not None:
            n = h.qty if d.decision == "SELL" else max(1, int(h.qty // 2))
            lines.append(f"Suggested: sell <b>{n:g} share{'s' if n != 1 else ''}</b>. After you sell in the Al Rajhi app, "
                         f"send <code>/sold {sym} {n:g} PRICE</code>.")
        elif d.invalidation:
            lines.append(f"🛑 I'll tell you to sell if it falls below {_f(d.invalidation)} ({(d.invalidation / price - 1):+.0%}).")
    else:
        lines.append(f"<b>What to do</b>\n{LABEL[d.decision]}.")

    if d.reasons:
        lines.append("\n<b>👍 Good signs</b>\n" + "\n".join(f"• {html.escape(r)}" for r in d.reasons[:5]))
    if d.risks:
        lines.append("\n<b>👎 Warning signs</b>\n" + "\n".join(f"• {html.escape(r)}" for r in d.risks[:5]))
    lines.append("\n<b>Quick check</b>\n" + checklist(row))
    lines.append("\n" + market_line(mv))
    lines.append(f"🎯 How reliable is this? {RELIABILITY.get(d.confidence, d.confidence)}.")
    lines.append("<i>A suggestion, not a guarantee. You decide.</i>")
    return "\n".join(lines)


def brief_text(market: str, session, mv: MarketView, ranked: list[tuple], holdings: list[tuple], todo: list[str]) -> str:
    """The one daily message per market.

    ranked: (symbol, name, decision, score, good_sign, why_not_yet)
    holdings: (symbol, name, decision, score, note, gain)
    todo: plain sentences of what to do today (empty = nothing to do)
    """
    flag = "🇺🇸 US" if market == "US" else "🇸🇦 Saudi"
    lines = [f"<b>{flag} daily summary · {session:%a %d %b}</b>", market_line(mv)]
    lines.append("\n<b>👉 To do today</b>")
    if todo:
        lines += [f"• {html.escape(t)}" for t in todo]
    else:
        lines.append("Nothing. ✅")
    if holdings:
        lines.append("\n<b>Your stocks</b>")
        for sym, name, dec, score, note, gain in holdings:
            lines.append(f"{SHORT[dec]} <b>{html.escape(display_name(sym, name))}</b> "
                         f"({'up' if gain >= 0 else 'down'} {abs(gain):.1%}): {html.escape(note or '')}")
    lines.append("\n<b>Best stocks right now</b>")
    if not ranked:
        lines.append("Nothing good enough to buy today. Waiting is fine. Good chances will come.")
    shown = ranked[:5]
    not_yet = {r[5] for r in shown if r[2] == "WATCH" and r[5]}
    common = not_yet.pop() if len(not_yet) == 1 and all(r[2] == "WATCH" for r in shown) else None
    for sym, name, dec, score, good, why_not in shown:
        text = good or ""
        if dec == "WATCH" and why_not and not common:
            text += ("; " if text else "") + "not yet: " + why_not
        lines.append(f"{SHORT[dec]} <b>{html.escape(display_name(sym, name))}</b>, {score:.0f}/100: {html.escape(text)}")
    if common:
        lines.append(f"👀 None of these is a buy yet, because {html.escape(common)}.")
    lines.append("\nDetails on any stock: /analyze followed by its name, e.g. /analyze aramco")
    return "\n".join(lines)
