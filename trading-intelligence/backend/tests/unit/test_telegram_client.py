import logging

import httpx
import pytest

from app.notify.telegram import TelegramClient, TelegramError

TOKEN = "123456:SECRET-token-value"


def client(handler):
    return TelegramClient(TOKEN, httpx.Client(transport=httpx.MockTransport(handler)))


def test_bad_token_format_rejected_early():
    with pytest.raises(TelegramError, match="looks wrong"):
        TelegramClient("not-a-token")


def test_error_from_telegram_never_contains_token():
    c = client(lambda r: httpx.Response(401, json={"ok": False, "error_code": 401, "description": f"Unauthorized {TOKEN}"}))
    with pytest.raises(TelegramError) as e:
        c.get_me()
    assert TOKEN not in str(e.value) and "401" in str(e.value)


def test_network_error_never_contains_token():
    def boom(r):
        raise httpx.ConnectError(f"failed for {r.url}")

    with pytest.raises(TelegramError) as e:
        client(boom).get_me()
    assert TOKEN not in str(e.value)


def test_httpx_url_logging_is_silenced():
    # httpx logs full URLs (which contain the token) at INFO.
    assert logging.getLogger("httpx").getEffectiveLevel() >= logging.WARNING


def test_send_message_payload():
    seen = {}

    def h(r):
        import json

        seen.update(json.loads(r.content))
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})

    client(h).send_message(42, "<b>hi</b>")
    assert seen == {"chat_id": 42, "text": "<b>hi</b>", "parse_mode": "HTML", "disable_web_page_preview": True}
