"""Simulated Monday 30 Nov 2026 US session with the investor's holdings.

Run with `pytest -s` to print the Telegram transcript. Quantities, prices and intraday moves are
EXAMPLES for the simulation, not real data or advice.
"""

import json
import os
from datetime import UTC, date, datetime
from decimal import Decimal as D

import httpx
import pytest
import redis as redis_lib
from sqlalchemy import text

from app.db import get_engine
from app.marketdata import store
from app.marketdata.types import Bar, Quote
from app.marketdata.yahoo import YahooClient
from app.notify.bot import Bot
from app.notify.telegram import TelegramClient

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif("DATABASE_URL" not in os.environ, reason="needs running stack"),
]

OWNER = 1111
META = {
    "NBIS": ("Nebius Group N.V.", "NasdaqGS"), "INTC": ("Intel Corporation", "NasdaqGS"),
    "CRWV": ("CoreWeave, Inc.", "NasdaqGS"), "ACN": ("Accenture plc", "NYSE"),
}
FRIDAY_CLOSE = {"NBIS": "89.46", "INTC": "57.40", "CRWV": "44.15", "ACN": "241.84"}  # real closes, 27 Nov 2026


def yahoo_handler(req):
    sym = req.url.path.rsplit("/", 1)[-1]
    if sym not in META:
        return httpx.Response(404)
    name, exch = META[sym]
    return httpx.Response(200, json={"chart": {"result": [{"meta": {
        "longName": name, "fullExchangeName": exch, "currency": "USD", "instrumentType": "EQUITY"}}], "error": None}})


class FakeTelegram:
    def __init__(self):
        self.sent, self.updates, self._n = [], [], 1

    def say(self, txt):
        self.updates.append({"update_id": self._n, "message": {"chat": {"id": OWNER}, "text": txt}})
        self._n += 1

    def handler(self, req):
        m = req.url.path.rsplit("/", 1)[-1]
        b = json.loads(req.content or b"{}")
        if m == "getMe":
            return httpx.Response(200, json={"ok": True, "result": {"username": "my_trading_advisor_bot"}})
        if m == "setMyCommands":
            return httpx.Response(200, json={"ok": True, "result": True})
        if m == "getUpdates":
            return httpx.Response(200, json={"ok": True, "result": [u for u in self.updates if u["update_id"] >= b["offset"]]})
        if m == "sendMessage":
            self.sent.append(b["text"])
            return httpx.Response(200, json={"ok": True, "result": {}})
        return httpx.Response(404, json={"ok": False})


def at(h, m=0, d=30):
    return datetime(2026, 11, d, h, m, tzinfo=UTC)


def quote(sym, price, ts):
    eng = get_engine()
    with eng.begin() as c:
        sid = c.execute(text("SELECT id FROM securities WHERE symbol=:s"), {"s": sym}).scalar_one()
        store.insert_quote(c, sid, Quote(D(price), ts, ts, "USD", True), "yahoo")


def close_bar(sym, day, close_ts, price):
    with get_engine().begin() as c:
        sid = c.execute(text("SELECT id FROM securities WHERE symbol=:s"), {"s": sym}).scalar_one()
        p = D(price)
        store.upsert_bars(c, sid, [Bar(day, close_ts, p, p, p, p, D(1000))], "yahoo")


def test_simulated_monday(capsys):
    eng = get_engine()
    with eng.begin() as c:
        c.execute(text("UPDATE telegram_link SET chat_id=NULL, pairing_code=NULL, update_offset=0 WHERE id=1"))
        c.execute(text("UPDATE notifications SET status='SKIPPED' WHERE status='PENDING'"))
    r = redis_lib.Redis.from_url(os.environ.get("REDIS_URL", "redis://localhost:6379/0").rsplit("/", 1)[0] + "/15")
    r.flushdb()
    tg = FakeTelegram()
    clock = {"now": at(6)}
    bot = Bot(eng, TelegramClient("123:abc", httpx.Client(transport=httpx.MockTransport(tg.handler))), r,
              now=lambda: clock["now"],
              prices=YahooClient(httpx.Client(transport=httpx.MockTransport(yahoo_handler)), min_interval_s=0, sleep=lambda s: None))
    bot.ensure_identity()
    tg.say(f"/start {bot.link()['pairing_code']}")
    bot.handle_updates(0)
    log = []

    def step(label, *msgs):
        for m in msgs:
            tg.say(m)
            log.append(f"\n🧑 YOU ({label}): {m}")
            n = len(tg.sent)
            bot.handle_updates(0)
            log.extend(f"🤖 BOT: {t}" for t in tg.sent[n:])

    def tick(label):
        n = len(tg.sent)
        bot.watch_health()
        bot.watch_positions()
        bot.send_pending()
        for t in tg.sent[n:]:
            log.append(f"\n🤖 BOT ({label}): {t}")

    # 09:00 Riyadh: laptop on. Record existing holdings (EXAMPLE numbers).
    r.set("heartbeat:notifier", at(21, 0, 29).isoformat())
    r.set("heartbeat:collector", clock["now"].isoformat())
    bot.announce_start()
    tick("09:00 Riyadh, laptop switched on")
    step("09:05", "/bought NBIS 10 95.20 fee 1.99", "/bought INTC 20 52.10", "/bought CRWV 15 48", "/bought ACN 3 250 fee 1.99")
    for s, p in FRIDAY_CLOSE.items():  # collector downloads history for the new stocks
        close_bar(s, date(2026, 11, 27), datetime(2026, 11, 27, 18, 0, tzinfo=UTC), p)
    step("09:10", "/stop NBIS 85", "/target ACN 260", "/sold CRWV 50 45", "/positions")

    # US session (17:30 Riyadh = 14:30 UTC). Collector polls quotes every 5 minutes.
    clock["now"] = at(15, 5)
    r.set("heartbeat:collector", clock["now"].isoformat())
    for s, p in {"NBIS": "88.10", "INTC": "60.45", "CRWV": "44.60", "ACN": "243.10"}.items():
        quote(s, p, at(15, 0))
    tick("18:05 Riyadh")

    clock["now"] = at(18, 5)
    r.set("heartbeat:collector", clock["now"].isoformat())
    for s, p in {"NBIS": "84.70", "INTC": "60.10", "CRWV": "45.20", "ACN": "244.00"}.items():
        quote(s, p, at(18, 0))
    tick("21:05 Riyadh")
    step("21:20", "/sold NBIS 10 84.60 fee 1.99")

    # Close 21:00 UTC (00:00 Riyadh). Collector stores the official closes; summary after +60 min.
    for s, p in {"INTC": "59.80", "CRWV": "45.05", "ACN": "245.30", "NBIS": "84.20"}.items():
        close_bar(s, date(2026, 11, 30), at(21), p)
    clock["now"] = at(22, 5)
    r.set("heartbeat:collector", clock["now"].isoformat())
    tick("01:05 Riyadh, after the US close")
    tick("01:06 Riyadh, a minute later (no repeats)")

    transcript = "\n".join(log)
    with capsys.disabled():
        print("\n========== SIMULATED TELEGRAM, MON 30 NOV 2026 ==========" + transcript)

    text_all = transcript
    assert "back online" in text_all
    assert text_all.count("Recorded:") == 5  # 4 buys + the NBIS sale
    assert "only hold 15" in text_all  # cannot sell 50 CRWV
    assert "hit your stop-loss" in text_all and text_all.count("hit your stop-loss") == 1
    assert "INTC is up" in text_all and text_all.count("INTC is up") == 1
    assert "market closed: your holdings" in text_all and text_all.count("market closed") == 1
    after_close = text_all.split("market closed")[-1]
    assert "<b>NBIS</b>" not in after_close  # sold, no longer listed as a holding
    assert "Realized from sales: −" in after_close  # the NBIS loss is shown
