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

import redis as redis_lib
from sqlalchemy import Engine, text

from app.marketdata import calendars
from app.marketdata.universe import MARKET_CALENDAR_MIC, MARKETS
from app.notify import queue
from app.notify.telegram import TelegramClient, TelegramError

log = logging.getLogger("notifier")

CODE_TTL = timedelta(hours=24)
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
    ):
        self.engine = engine
        self.tg = tg
        self.redis = redis
        self.now = now
        self._collector_ok: bool | None = None
        self._provider_status: str | None = None

    # ---------- identity & pairing ----------
    def link(self) -> dict:
        with self.engine.connect() as c:
            return dict(c.execute(text("SELECT * FROM telegram_link WHERE id = 1")).mappings().one())

    def ensure_identity(self) -> None:
        me = self.tg.get_me()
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
        else:
            self.tg.send_message(chat, "Commands:\n/status: system and market summary")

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
        lines.append("Trading ideas: not built yet")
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
            queue.enqueue(c, f"online:{now.isoformat()}", body)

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
