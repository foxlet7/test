"""The investor's private Telegram bot: pairing, commands, sending queued alerts, health alerts.

Pairing: the status page (only reachable on the laptop) shows a "Connect Telegram" link that
contains a one-time code. Only a chat that sends `/start <that code>` becomes the owner. Every
other chat is ignored, even if someone finds the bot's username.
"""

from __future__ import annotations

import html
import logging
import secrets
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import redis as redis_lib
from sqlalchemy import Engine, text

from app.marketdata import calendars
from app.marketdata.universe import MARKET_CALENDAR_MIC, MARKETS, market_of
from app.marketdata.yahoo import YahooClient
from app.notify import queue
from app.notify.commands import HELP, Commands, fmt, signed
from app.notify.telegram import TelegramClient, TelegramError
from app.portfolio import ledger, levels, protect
from app.intel.engine import IntelEngine, set_cash
from app.signals.engine import ENABLED, SignalEngine

log = logging.getLogger("notifier")

CODE_TTL = timedelta(hours=24)
BIG_MOVE_PCT = Decimal("5")
BOT_COMMANDS = [
    ("brief", "Today's investment brief"),
    ("analyze", "Full analysis of a stock: /analyze NVDA"),
    ("cash", "Tell me your cash: /cash 306.78 USD"),
    ("performance", "How past decisions turned out"),
    ("positions", "What I hold and my profit/loss"),
    ("bought", "Record a purchase: /bought NBIS 10 95.20"),
    ("sold", "Record a sale: /sold NBIS 10 101.50"),
    ("stop", "Stop-loss alert: /stop NBIS 85"),
    ("target", "Target alert: /target NBIS 120"),
    ("undo", "Cancel the last /bought or /sold"),
    ("status", "System and market summary"),
    ("help", "How to use this bot"),
]
HEARTBEAT_STALE = timedelta(minutes=5)
RIYADH_FMT = "%a %d %b %H:%M"


def riyadh(dt: datetime) -> str:
    return dt.astimezone(calendars.RIYADH).strftime(RIYADH_FMT)


class Bot:
    def __init__(
        self,
        engine: Engine,
        tg: TelegramClient,
        redis: redis_lib.Redis,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        prices: YahooClient | None = None,
        risk_pct: float = 0.005,
        signal_loader=None,
        intel_loader=None,
    ):
        self.engine = engine
        self.tg = tg
        self.redis = redis
        self.now = now
        self.commands = Commands(engine, prices, lambda: self.now())
        kw = {"loader": signal_loader} if signal_loader else {}
        self.signals = SignalEngine(engine, lambda: self.now(), risk_pct=risk_pct, **kw)
        self.intel = IntelEngine(engine, lambda: self.now(), loader=intel_loader)
        self._collector_ok: bool | None = None
        self._provider_status: str | None = None

    # ---------- identity & pairing ----------
    def link(self) -> dict:
        with self.engine.connect() as c:
            return dict(c.execute(text("SELECT * FROM telegram_link WHERE id = 1")).mappings().one())

    def ensure_identity(self) -> None:
        me = self.tg.get_me()
        try:
            self.tg.set_commands(BOT_COMMANDS)
        except TelegramError as exc:  # only the menu; not critical
            log.warning("could not set command menu: %s", exc)
        with self.engine.begin() as c:
            c.execute(text("UPDATE telegram_link SET bot_username = :u WHERE id = 1"), {"u": me.get("username")})
        self.refresh_code()

    def refresh_code(self, force: bool = False) -> None:
        link = self.link()
        if link["chat_id"]:
            return
        stale = not link["pairing_code"] or self.now() - link["code_created_at"] > CODE_TTL
        if stale or force:
            with self.engine.begin() as c:
                c.execute(
                    text("UPDATE telegram_link SET pairing_code = :p, code_created_at = :t WHERE id = 1"),
                    {"p": secrets.token_hex(4), "t": self.now()},
                )

    # ---------- incoming messages ----------
    def handle_updates(self, timeout: int = 20) -> int:
        link = self.link()
        updates = self.tg.get_updates(link["update_offset"], timeout)
        for u in updates:
            msg = u.get("message") or {}
            chat = (msg.get("chat") or {}).get("id")
            txt = (msg.get("text") or "").strip()
            if chat is not None and txt:
                self._on_message(int(chat), txt)
            with self.engine.begin() as c:
                c.execute(text("UPDATE telegram_link SET update_offset = :o WHERE id = 1"), {"o": u["update_id"] + 1})
        return len(updates)

    def _on_message(self, chat: int, txt: str) -> None:
        link = self.link()
        owner = link["chat_id"]
        if owner is None:
            parts = txt.split()
            if parts[0] == "/start" and len(parts) == 2 and link["pairing_code"] and secrets.compare_digest(
                parts[1], link["pairing_code"]
            ):
                with self.engine.begin() as c:
                    c.execute(
                        text("UPDATE telegram_link SET chat_id = :c, linked_at = now(), pairing_code = NULL WHERE id = 1"),
                        {"c": chat},
                    )
                    c.execute(
                        text("INSERT INTO audit_log (actor, action, entity) VALUES ('investor', 'TELEGRAM_LINKED', 'telegram_link')")
                    )
                self.tg.send_message(
                    chat,
                    "✅ <b>Connected.</b>\n\nThis bot now belongs to you. You will get alerts here: "
                    "system status now, and trading ideas once that part is built.\n\n"
                    "Send /status at any time for a summary.",
                )
                log.info("telegram linked")
            elif parts[0] == "/start":
                self.tg.send_message(
                    chat, "To connect, open the status page on your laptop (http://127.0.0.1:8000) and press <b>Connect Telegram</b>."
                )
            return  # nothing else is answered before pairing
        if chat != owner:
            log.warning("ignored a message from an unknown chat")
            return
        cmd = txt.split()[0].lower()
        if cmd in ("/status", "/start"):
            self.tg.send_message(chat, self.status_text())
            return
        if cmd in ("/ideas", "/practice", "/signals"):
            self.tg.send_message(chat, self.signals.practice_text())
            return
        if cmd in ("/brief", "/recommendations"):
            with self.engine.connect() as c:
                body = c.execute(text("SELECT body FROM notifications WHERE dedup_key LIKE 'intel:brief:%' "
                                      "ORDER BY created_at DESC LIMIT 2")).scalars().all()
            self.tg.send_message(chat, "\n\n".join(body) if body else
                                 "No brief yet. It is produced after each market close (Saudi ~16:00, US ~01:00 Riyadh).")
            return
        if cmd == "/analyze":
            parts = txt.split(maxsplit=1)
            if len(parts) != 2:
                self.tg.send_message(chat, "Send /analyze and a company name or code, e.g. /analyze aramco, "
                                           "/analyze أرامكو, /analyze apple or /analyze 2222")
                return
            self.tg.send_message(chat, "Analysing… (about 10 seconds)")
            try:
                self.tg.send_message(chat, self.intel.analyze_symbol(parts[1]))
            except Exception:
                log.exception("analyze failed")
                self.tg.send_message(chat, "Sorry, the analysis failed. Try again in a minute.")
            return
        if cmd == "/performance":
            self.tg.send_message(chat, self.intel.performance_text())
            return
        if cmd == "/cash":
            parts = txt.replace(",", ".").split()
            try:
                amount = float(parts[1])
                cur = (parts[2] if len(parts) > 2 else "USD").upper()
                if cur not in ("USD", "SAR") or amount < 0:
                    raise ValueError
            except (IndexError, ValueError):
                self.tg.send_message(chat, "Use: /cash 306.78 USD (or SAR). This is the cash available to invest.")
                return
            set_cash(self.engine, cur, amount)
            self.tg.send_message(chat, f"💵 Cash set: {amount:,.2f} {cur}. Position sizes will use it.")
            return
        reply = self.commands.handle(txt)
        self.tg.send_message(chat, reply or HELP)

    def status_text(self) -> str:
        now = self.now()
        lines = ["<b>System status</b>"]
        hb = self.redis.get("heartbeat:collector")
        alive = bool(hb) and now - datetime.fromisoformat(hb.decode()) < HEARTBEAT_STALE
        lines.append(f"Price collector: {'✅ running' if alive else '⚠️ not running'}")
        with self.engine.connect() as c:
            mode = c.execute(text("SELECT mode FROM system_state WHERE id = 1")).scalar()
            prov = c.execute(
                text("SELECT h.status FROM provider_health h ORDER BY h.ts DESC LIMIT 1")
            ).scalar()
            loaded = c.execute(
                text(
                    "SELECT count(DISTINCT security_id) FROM candles WHERE interval = '1d'"
                )
            ).scalar()
            total = c.execute(text("SELECT count(*) FROM securities WHERE active")).scalar()
        lines.append(f"Price source: {'✅ working' if prov == 'UP' else ('⚠️ ' + (prov or 'not checked yet'))}")
        lines.append(f"Stocks with price history: {loaded} / {total}")
        lines.append("")
        for g in MARKETS:
            st = calendars.status(MARKET_CALENDAR_MIC[g], now)
            name = "🇺🇸 US" if g == "US" else "🇸🇦 Saudi"
            when = f"closes {st['closes_riyadh']}" if st["state"] == "OPEN" else f"opens {st['next_open_riyadh']}"
            lines.append(f"{name}: {'open' if st['state'] == 'OPEN' else 'closed'} ({when}, Riyadh time)")
        lines.append("")
        lines.append(f"Mode: {html.escape(mode or '?')} (practice, no real money)" if mode == "PAPER" else f"Mode: {html.escape(mode or '?')}")
        lines.append("Investment engine: analyses 🇺🇸 US and 🇸🇦 Saudi stocks after each close. /brief · /analyze SYMBOL")
        lines.append("Your holdings: /positions")
        return "\n".join(lines)

    # ---------- outgoing ----------
    def send_pending(self) -> int:
        owner = self.link()["chat_id"]
        if owner is None:
            return 0
        sent = 0
        with self.engine.connect() as c:
            items = queue.pending(c)
        for n in items:
            try:
                self.tg.send_message(owner, n["body"])
            except TelegramError as exc:
                with self.engine.begin() as c:
                    queue.mark_failed(c, n["id"], str(exc))
                log.warning("send failed: %s", exc)
                continue
            with self.engine.begin() as c:
                queue.mark_sent(c, n["id"])
            sent += 1
        return sent

    def announce_start(self) -> None:
        """Called when the notifier starts (laptop on / system started)."""
        now = self.now()
        hb = self.redis.get("heartbeat:notifier")
        if hb:
            last = datetime.fromisoformat(hb.decode())
            body = f"✅ <b>System back online</b> ({riyadh(now)}).\nIt was offline since about {riyadh(last)}."
        else:
            body = f"✅ <b>System started</b> ({riyadh(now)})."
        with self.engine.begin() as c:
            queue.enqueue(c, f"online:{now.isoformat()}:{secrets.token_hex(4)}", body)  # one per start

    def beat(self) -> None:
        self.redis.set("heartbeat:notifier", self.now().isoformat(), ex=7 * 24 * 3600)

    def watch_health(self) -> None:
        """Alert once when the collector or the price source goes down, and once when it recovers."""
        now = self.now()
        hb = self.redis.get("heartbeat:collector")
        ok = bool(hb) and now - datetime.fromisoformat(hb.decode()) < HEARTBEAT_STALE
        with self.engine.begin() as c:
            if self._collector_ok is not None and ok != self._collector_ok:
                key = f"collector:{'up' if ok else 'down'}:{now:%Y%m%d%H%M}"
                body = ("✅ Price collector is running again." if ok else
                        "⚠️ <b>Price collector stopped.</b>\nPrices are not being updated. Restart with stop.bat then start.bat.")
                queue.enqueue(c, key, body)
            self._collector_ok = ok

            status = c.execute(
                text(
                    "SELECT h.status FROM provider_health h JOIN providers p ON p.id = h.provider_id "
                    "WHERE p.name = 'yahoo' ORDER BY h.ts DESC LIMIT 1"
                )
            ).scalar()
            if status and status != self._provider_status:
                if status == "DOWN" or (status == "UP" and self._provider_status == "DOWN"):
                    body = ("⚠️ <b>Price source not working.</b>\nNo new prices are arriving. "
                            "No trading ideas will be sent until it recovers." if status == "DOWN"
                            else "✅ Price source is working again.")
                    queue.enqueue(c, f"provider:{status}:{now:%Y%m%d%H}", body)
                self._provider_status = status

    # ---------- the investor's own holdings ----------
    def watch_positions(self) -> None:
        """Stop-loss / target / big-move alerts while a market is open, and a summary after each close."""
        now = self.now()
        with self.engine.connect() as c:
            pos = ledger.positions(c)
            lv = levels.active_levels(c)
            prices = {p.security_id: levels.latest_price(c, p.security_id, now) for p in pos}
        if not pos:
            return
        with self.engine.begin() as c:
            for p in pos:
                lp = prices.get(p.security_id)
                if not lp or lp["kind"] != "live":
                    continue  # levels are only checked against prices from the current session
                price, sym, cur = lp["price"], html.escape(p.symbol), p.currency
                lvl = lv.get(p.security_id, {})
                stop, target = lvl.get("STOP"), lvl.get("TARGET")
                if stop and lp["ts"] > stop["created_at"] and price <= stop["price"]:
                    levels.mark_triggered(c, stop["id"], price)
                    queue.enqueue(c, f"level:{stop['id']}",
                        f"🛑 <b>{sym} hit your stop-loss</b>\nPrice {fmt(price)} {cur} ≤ your stop {fmt(stop['price'])}.\n"
                        f"Your plan says: sell to limit the loss.\nIf you sell in the Al Rajhi app, then send:\n"
                        f"<code>/sold {sym} {p.qty.normalize():f} PRICE</code>\n"
                        f"(Price from a free source, may be ~15 min delayed. Check the live price in your app.)")
                if target and lp["ts"] > target["created_at"] and price >= target["price"]:
                    levels.mark_triggered(c, target["id"], price)
                    queue.enqueue(c, f"level:{target['id']}",
                        f"🎯 <b>{sym} reached your target</b>\nPrice {fmt(price)} {cur} ≥ your target {fmt(target['price'])}.\n"
                        f"Consider taking profit (all or part). If you sell, send:\n<code>/sold {sym} SHARES PRICE</code>")
                if not stop:
                    ps = protect.suggested_stop(c, p.security_id, p.opened_at)
                    if ps and price <= Decimal(str(ps)):
                        queue.enqueue(c, f"protect:{p.security_id}:{now:%Y%m%d}",
                            f"🔴 <b>Consider selling {sym}</b>\nThe price ({fmt(price)} {cur}) fell below its safety level "
                            f"{fmt(Decimal(str(ps)))}. Its rise seems to be over, and selling now limits further losses.\n"
                            f"If you sell in the Al Rajhi app, then send <code>/sold {sym} {p.qty.normalize():f} PRICE</code>.\n"
                            "(My prices can be ~15 minutes late, so check the price in your app first.)")
                if lp.get("prev_close"):
                    chg = (price / lp["prev_close"] - 1) * 100
                    if abs(chg) >= BIG_MOVE_PCT:
                        direction = "down" if chg < 0 else "up"
                        icon = "📉" if chg < 0 else "📈"
                        queue.enqueue(c, f"move:{p.security_id}:{direction}:{now:%Y%m%d}",
                            f"{icon} <b>{sym} is {direction} {abs(chg):.1f}% today</b> ({fmt(price)} {cur}).\n"
                            "No action needed unless it reaches your stop-loss or target. /positions for details.")
            # After-close summary, once per session per market that you hold.
            for market in {market_of(p.mic) for p in pos}:
                s = calendars.last_completed_session(MARKET_CALENDAR_MIC[market], now, settle=timedelta(minutes=60))
                if s and now - s.close < timedelta(hours=12):
                    key = f"summary:{market}:{s.day}"
                    title = f"{'🇺🇸 US' if market == 'US' else '🇸🇦 Saudi'} market closed: your holdings"
                    queue.enqueue(c, key, self.commands.positions_text(title))

    def run_signals(self) -> None:
        # The old S2 breakout scan is retired (superseded by the investment engine); open practice
        # positions it created are still managed until they close.
        for setup in ENABLED:
            try:
                self.signals.manage(setup)
            except Exception:
                log.exception("practice management failed for %s", setup.market)
        for market in ("SA", "US"):
            try:
                self.intel.run(market)
            except Exception:
                log.exception("investment engine failed for %s", market)
