"""Telegram commands for reporting the investor's own trades and holdings.

/bought NBIS 10 95.20 [fee 1.5]   record a purchase you made in your broker app
/sold NBIS 10 101.50 [fee 1.5]    record a sale
/stop NBIS 85     |  /stop NBIS off      stop-loss level to watch
/target NBIS 120  |  /target NBIS off    target level to watch
/positions                         what you hold, with profit/loss
/undo                              reverse the last /bought or /sold
"""

from __future__ import annotations

import html
from datetime import datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import Engine

from app.core.money import USD_SAR_PEG
from app.marketdata.registry import UnknownSymbol, ensure_security, find_security
from app.marketdata.yahoo import YahooClient
from app.portfolio import ledger, levels, protect

# Fee per order when the investor does not type one. US value from an Al Rajhi Capital contract
# note (2026-11-30): 2.07 USD on an 89.09 USD order = 1.80 + 15% VAT, apparently a minimum.
DEFAULT_FEE = {"USD": Decimal("2.07"), "SAR": None}

HELP = (
    "<b>Tell me about your trades</b> (after you place them in the Al Rajhi app):\n"
    "/bought NBIS 10 95.20: you bought 10 NBIS at 95.20\n"
    "/sold NBIS 10 101.50: you sold 10 NBIS at 101.50\n"
    "   add <code>fee 1.5</code> at the end to record the broker fee\n"
    "/stop NBIS 85: warn me if NBIS falls to 85\n"
    "/target NBIS 120: tell me when NBIS reaches 120\n"
    "/positions: what you hold and your profit/loss\n"
    "/brief: today's investment brief (best opportunities, your holdings)\n"
    "/analyze NVDA: full analysis of one stock\n"
    "/cash 306.78 USD: the cash you have available (for position sizes)\n"
    "/performance: how past decisions turned out\n"
    "/undo: cancel the last /bought or /sold\n"
    "/status: system and market summary\n\n"
    "Saudi stocks use their number, e.g. /bought 2222 50 26.40"
)


class CommandError(ValueError):
    pass


def _num(s: str, what: str) -> Decimal:
    try:
        v = Decimal(s.replace(",", "."))
    except InvalidOperation:
        raise CommandError(f"'{html.escape(s)}' is not a valid {what}.") from None
    if not v.is_finite() or v <= 0:
        raise CommandError(f"The {what} must be above zero.")
    return v


def fmt(v: Decimal | None, places: int = 2) -> str:
    if v is None:
        return "—"
    return f"{v:,.{places}f}"


def signed(v: Decimal, places: int = 2) -> str:
    return ("+" if v >= 0 else "−") + f"{abs(v):,.{places}f}"


class Commands:
    def __init__(self, engine: Engine, prices: YahooClient | None, now):
        self.engine = engine
        self.prices = prices
        self.now = now

    def handle(self, txt: str) -> str | None:
        parts = txt.replace("@", " ").split()
        if not parts:
            return None
        cmd = parts[0].lower().lstrip("/")
        args = parts[1:]
        try:
            if cmd in ("bought", "buy"):
                return self._trade("BUY", args)
            if cmd in ("sold", "sell"):
                return self._trade("SELL", args)
            if cmd in ("stop", "target"):
                return self._level(cmd.upper(), args)
            if cmd in ("positions", "p", "portfolio", "holdings"):
                return self.positions_text()
            if cmd == "undo":
                return self._undo()
            if cmd in ("help", "commands"):
                return HELP
        except (CommandError, ledger.TradeError, UnknownSymbol) as exc:
            return f"⚠️ {html.escape(str(exc))}\n\nSend /help for examples."
        return None

    # ---- trades ----
    def _trade(self, side: str, args: list[str]) -> str:
        fee: Decimal | None = None
        if len(args) >= 5 and args[-2].lower() == "fee":
            try:
                fee = Decimal(args[-1].replace(",", "."))
            except InvalidOperation:
                raise CommandError("The fee must be a number, e.g. fee 2.07") from None
            args = args[:-2]
        if len(args) != 3:
            verb = "bought" if side == "BUY" else "sold"
            raise CommandError(f"Use: /{verb} SYMBOL SHARES PRICE, e.g. /{verb} NBIS 10 95.20")
        if self.prices is None:
            raise CommandError("Price source not available right now. Try again in a minute.")
        sec = ensure_security(self.engine, self.prices, args[0])
        qty, price = _num(args[1], "number of shares"), _num(args[2], "price")
        fee_estimated = fee is None
        if fee is None:
            fee = DEFAULT_FEE.get(sec["currency"]) or Decimal(0)
        with self.engine.begin() as c:
            ledger.record_trade(c, sec["id"], sec["currency"], side, qty, price, fee, self.now(), "reported via Telegram")
            lp = levels.latest_price(c, sec["id"], self.now())
            pos = next((p for p in ledger.positions(c) if p.security_id == sec["id"]), None)
        cur = sec["currency"]
        name = html.escape(sec["name"] or sec["symbol"])
        verb = "Bought" if side == "BUY" else "Sold"
        lines = [f"✅ <b>Recorded:</b> {verb} {fmt(qty, 0) if qty == qty.to_integral() else qty} "
                 f"{html.escape(sec['symbol'])} ({name}) at {fmt(price)} {cur}" + (f", fee {fmt(fee)} {cur}" if fee else "")]
        if fee and qty * price > 0 and fee / (qty * price) >= Decimal("0.01"):
            lines.append(f"💡 The fee is {fee / (qty * price):.1%} of this order. Paid again when you sell, the stock must "
                         f"rise about {2 * fee / (qty * price):.1%} just to break even. Fewer, larger orders cost less.")
        if pos:
            lines.append(f"You now hold {pos.qty.normalize():f} shares, average cost {fmt(pos.avg_cost)} {cur}.")
        else:
            lines.append(f"You no longer hold {html.escape(sec['symbol'])}.")
        if lp:
            gap = abs(price / lp["price"] - 1)
            if gap > Decimal("0.25"):
                lines.append(f"⚠️ That price is {gap:.0%} away from the last known price ({fmt(lp['price'])}). "
                             "If it's a typo, send /undo.")
        else:
            lines.append("Price history for this stock is being downloaded (a few minutes).")
        if side == "BUY" and pos:
            lines.append(f"\nTip: set a stop-loss so I can warn you: /stop {html.escape(sec['symbol'])} PRICE")
        if fee_estimated and fee:
            lines.append(f"(Fee not entered: I used your usual {fmt(fee)} {cur}. If it was different, /undo and add e.g. <code>fee 2.07</code>.)")
        elif fee_estimated:
            lines.append("(No fee entered. Add e.g. <code>fee 9.50</code> next time for exact profit/loss.)")
        lines.append("Reminder: this only records your trade. I never place orders.")
        return "\n".join(lines)

    def _undo(self) -> str:
        with self.engine.begin() as c:
            undone = ledger.undo_last(c, self.now())
        if not undone:
            return "There is no trade to undo."
        verb = "purchase" if undone["side"] == "BUY" else "sale"
        return (f"↩️ Cancelled your last {verb}: {undone['qty'].normalize():f} {html.escape(undone['symbol'])} "
                f"at {fmt(undone['price'])} {undone['currency']}. (Kept in the history as a correction.)")

    # ---- levels ----
    def _level(self, kind: str, args: list[str]) -> str:
        word = "stop-loss" if kind == "STOP" else "target"
        if len(args) != 2:
            raise CommandError(f"Use: /{kind.lower()} SYMBOL PRICE, or /{kind.lower()} SYMBOL off")
        sec = find_security(self.engine, args[0].upper().removesuffix(".SR"))
        with self.engine.begin() as c:
            if not sec or ledger.held_qty(c, sec["id"]) <= 0:
                raise CommandError(f"You don't hold {args[0].upper()}. Record it first with /bought.")
            if args[1].lower() in ("off", "none", "remove"):
                levels.set_level(c, sec["id"], kind, None)
                return f"Removed the {word} for {html.escape(sec['symbol'])}."
            price = _num(args[1], "price")
            lp = levels.latest_price(c, sec["id"], self.now())
            if lp and kind == "STOP" and price >= lp["price"]:
                raise CommandError(f"A stop-loss must be below the current price ({fmt(lp['price'])}).")
            if lp and kind == "TARGET" and price <= lp["price"]:
                raise CommandError(f"A target must be above the current price ({fmt(lp['price'])}).")
            levels.set_level(c, sec["id"], kind, price, self.now())
        icon = "🛑" if kind == "STOP" else "🎯"
        return (f"{icon} {word.capitalize()} for {html.escape(sec['symbol'])} set at {fmt(price)} {sec['currency']}. "
                "I'll message you when the price reaches it (checked every 5 minutes while the market is open).")

    # ---- summary ----
    def positions_text(self, title: str = "Your holdings") -> str:
        now = self.now()
        with self.engine.connect() as c:
            pos = ledger.positions(c)
            lv = levels.active_levels(c)
            prices = {p.security_id: levels.latest_price(c, p.security_id, now) for p in pos}
            pstops = {p.security_id: protect.suggested_stop(c, p.security_id, p.opened_at) for p in pos}
        if not pos:
            return "You have no holdings recorded. Use /bought to add one, e.g. /bought NBIS 10 95.20"
        lines = [f"<b>{title}</b>"]
        total_sar = Decimal(0)
        for p in pos:
            lp = prices.get(p.security_id)
            sym = html.escape(p.symbol)
            line = f"\n<b>{sym}</b> · {p.qty.normalize():f} shares · avg {fmt(p.avg_cost)} {p.currency}"
            if lp:
                value = p.qty * lp["price"]
                pnl = value - p.cost_basis
                pct = pnl / p.cost_basis * 100 if p.cost_basis else Decimal(0)
                when = "now" if lp["kind"] == "live" else "last close"
                day = ""
                if lp.get("prev_close"):
                    d = (lp["price"] / lp["prev_close"] - 1) * 100
                    day = f" (today {signed(d, 1)}%)" if lp["kind"] == "live" else ""
                line += f"\n   {when}: {fmt(lp['price'])}{day} · P/L {signed(pnl)} {p.currency} ({signed(pct, 1)}%)"
                total_sar += pnl * (USD_SAR_PEG if p.currency == "USD" else 1)
            else:
                line += "\n   price: downloading…"
            lvl = lv.get(p.security_id, {})
            extras = []
            if "STOP" in lvl:
                extras.append(f"stop {fmt(lvl['STOP']['price'])}")
            if "TARGET" in lvl:
                extras.append(f"target {fmt(lvl['TARGET']['price'])}")
            ps = pstops.get(p.security_id)
            if "STOP" not in lvl and ps:
                extras.append(f"safety sell level {fmt(Decimal(str(ps)))} (set by the system)")
            line += "\n   " + (" · ".join(extras) if extras else f"no stop-loss set: /stop {sym} PRICE")
            lines.append(line)
        lines.append(f"\n<b>Open positions P/L: {signed(total_sar)} SAR</b>")
        with self.engine.connect() as c:
            closed = [p for p in ledger.positions(c, include_closed=True) if p.realized_pnl]
        if closed:
            realized = sum(p.realized_pnl * (USD_SAR_PEG if p.currency == "USD" else 1) for p in closed)
            lines.append(f"<b>Realized from sales: {signed(realized)} SAR</b>")
        lines.append("(Fees counted where you entered them. USD converted at 3.75.)")
        lines.append("Prices from a free source; live prices may be ~15 min delayed.")
        return "\n".join(lines)
