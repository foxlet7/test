"""Minimal client for the official Telegram Bot API (https://core.telegram.org/bots/api).

The token is part of every request URL, so it must never reach a log or an error message:
- the `httpx` logger (which logs URLs) is raised to WARNING;
- every error text passes through `_scrub`.
"""

from __future__ import annotations

import logging

import httpx

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

API = "https://api.telegram.org"


class TelegramError(RuntimeError):
    pass


class TelegramClient:
    def __init__(self, token: str, client: httpx.Client | None = None):
        if not token or ":" not in token:
            raise TelegramError("The Telegram token looks wrong. Copy it again from @BotFather.")
        self._token = token
        self._client = client or httpx.Client(timeout=httpx.Timeout(40.0, connect=10.0))

    def _scrub(self, text: str) -> str:
        return text.replace(self._token, "<token>")

    def _call(self, method: str, payload: dict | None = None) -> object:
        try:
            r = self._client.post(f"{API}/bot{self._token}/{method}", json=payload or {})
        except httpx.HTTPError as exc:
            raise TelegramError(self._scrub(f"{method}: {type(exc).__name__}: {exc}")) from None
        try:
            body = r.json()
        except ValueError:
            raise TelegramError(f"{method}: HTTP {r.status_code}, reply was not JSON") from None
        if not body.get("ok"):
            # 401 = token wrong or revoked; 403 = the user blocked the bot.
            raise TelegramError(self._scrub(f"{method}: {body.get('error_code')} {body.get('description')}"))
        return body["result"]

    def get_me(self) -> dict:
        return self._call("getMe")

    def get_updates(self, offset: int, timeout: int = 20) -> list[dict]:
        return self._call("getUpdates", {"offset": offset, "timeout": timeout, "allowed_updates": ["message"]})

    def send_message(self, chat_id: int, text: str) -> dict:
        return self._call(
            "sendMessage",
            {"chat_id": chat_id, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True},
        )

    def set_commands(self, commands: list[tuple[str, str]]) -> None:
        """The command menu shown next to the message box in Telegram."""
        self._call("setMyCommands", {"commands": [{"command": c, "description": d} for c, d in commands]})
