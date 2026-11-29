"""The investor's bot against the throwaway database, a separate Redis DB and a fake Telegram."""

import json
import os
from datetime import UTC, datetime, timedelta

import httpx
import pytest
import redis as redis_lib
from sqlalchemy import text

from app.db import get_engine
from app.notify import queue
from app.notify.bot import Bot
from app.notify.telegram import TelegramClient

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif("DATABASE_URL" not in os.environ, reason="needs running stack"),
]

OWNER, STRANGER = 1111, 9999


class FakeTelegram:
    def __init__(self):
        self.sent: list[tuple[int, str]] = []
        self.updates: list[dict] = []
        self.fail_sends = False
        self._next = 1

    def say(self, chat, txt):
        self.updates.append({"update_id": self._next, "message": {"chat": {"id": chat}, "text": txt}})
        self._next += 1

    def handler(self, req: httpx.Request) -> httpx.Response:
        method = req.url.path.rsplit("/", 1)[-1]
        body = json.loads(req.content or b"{}")
        if method == "getMe":
            return httpx.Response(200, json={"ok": True, "result": {"username": "my_test_bot"}})
        if method == "getUpdates":
            ups = [u for u in self.updates if u["update_id"] >= body["offset"]]
            return httpx.Response(200, json={"ok": True, "result": ups})
        if method == "sendMessage":
            if self.fail_sends:
                return httpx.Response(502, json={"ok": False, "error_code": 502, "description": "Bad Gateway"})
            self.sent.append((body["chat_id"], body["text"]))
            return httpx.Response(200, json={"ok": True, "result": {"message_id": len(self.sent)}})
        return httpx.Response(404, json={"ok": False})


@pytest.fixture
def setup():
    eng = get_engine()
    with eng.begin() as c:
        c.execute(text("UPDATE telegram_link SET chat_id=NULL, linked_at=NULL, pairing_code=NULL, update_offset=0 WHERE id=1"))
        c.execute(text("UPDATE notifications SET status='SKIPPED' WHERE status='PENDING'"))
    r = redis_lib.Redis.from_url(os.environ.get("REDIS_URL", "redis://localhost:6379/0").rsplit("/", 1)[0] + "/15")
    r.flushdb()
    fake = FakeTelegram()
    tg = TelegramClient("123:abc", httpx.Client(transport=httpx.MockTransport(fake.handler)))
    bot = Bot(eng, tg, r)
    bot.ensure_identity()
    return bot, fake, r


def code(bot):
    return bot.link()["pairing_code"]


def test_pairing_requires_the_one_time_code(setup):
    bot, fake, _ = setup
    assert bot.link()["bot_username"] == "my_test_bot" and len(code(bot)) == 8

    fake.say(STRANGER, "/start wrongcode")
    fake.say(STRANGER, "/status")
    bot.handle_updates(0)
    assert bot.link()["chat_id"] is None
    assert all("Connected" not in t for _, t in fake.sent)
    assert not any("System status" in t for _, t in fake.sent)  # nothing answered before pairing

    fake.say(OWNER, f"/start {code(bot)}")
    bot.handle_updates(0)
    assert bot.link()["chat_id"] == OWNER and bot.link()["pairing_code"] is None
    assert fake.sent[-1][0] == OWNER and "Connected" in fake.sent[-1][1]


def test_only_owner_is_answered_after_pairing(setup):
    bot, fake, _ = setup
    fake.say(OWNER, f"/start {code(bot)}")
    bot.handle_updates(0)
    n = len(fake.sent)
    fake.say(STRANGER, "/status")
    bot.handle_updates(0)
    assert len(fake.sent) == n  # stranger ignored
    fake.say(OWNER, "/status")
    bot.handle_updates(0)
    assert fake.sent[-1][0] == OWNER and "System status" in fake.sent[-1][1]


def test_updates_are_not_processed_twice(setup):
    bot, fake, _ = setup
    fake.say(OWNER, f"/start {code(bot)}")
    assert bot.handle_updates(0) == 1
    assert bot.handle_updates(0) == 0  # offset moved past it


def test_queue_dedup_send_and_retry(setup):
    bot, fake, _ = setup
    with get_engine().begin() as c:
        assert queue.enqueue(c, "same-key", "hello") is True
        assert queue.enqueue(c, "same-key", "hello") is False  # no duplicate alerts
    assert bot.send_pending() == 0  # not paired yet: nothing is sent anywhere

    fake.say(OWNER, f"/start {code(bot)}")
    bot.handle_updates(0)
    fake.fail_sends = True
    bot.send_pending()
    with get_engine().connect() as c:
        row = c.execute(text("SELECT status, attempts FROM notifications WHERE dedup_key='same-key'")).one()
    assert row.status == "PENDING" and row.attempts == 1  # will retry

    fake.fail_sends = False
    assert bot.send_pending() == 1
    assert fake.sent[-1] == (OWNER, "hello")


def test_health_alerts_on_transitions_only(setup):
    bot, fake, r = setup
    fake.say(OWNER, f"/start {code(bot)}")
    bot.handle_updates(0)
    t0 = datetime(2026, 11, 30, 18, 0, tzinfo=UTC)
    bot.now = lambda: t0
    r.set("heartbeat:collector", t0.isoformat())
    bot.watch_health()  # first look: running, no alert
    bot.now = lambda: t0 + timedelta(minutes=10)  # heartbeat now 10 minutes old
    bot.watch_health()
    bot.watch_health()  # still down: no second alert
    bot.send_pending()
    downs = [t for _, t in fake.sent if "collector stopped" in t]
    assert len(downs) == 1

    r.set("heartbeat:collector", (t0 + timedelta(minutes=10)).isoformat())
    bot.watch_health()
    bot.send_pending()
    assert "running again" in fake.sent[-1][1]


def test_announce_start_mentions_downtime(setup):
    bot, fake, r = setup
    fake.say(OWNER, f"/start {code(bot)}")
    bot.handle_updates(0)
    bot.now = lambda: datetime(2026, 11, 30, 6, 0, tzinfo=UTC)
    r.set("heartbeat:notifier", datetime(2026, 11, 29, 20, 0, tzinfo=UTC).isoformat())
    bot.announce_start()
    bot.send_pending()
    assert "back online" in fake.sent[-1][1] and "Sun 29 Nov 23:00" in fake.sent[-1][1]
