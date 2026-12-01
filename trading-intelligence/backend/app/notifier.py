"""Notifier worker: runs the investor's Telegram bot in its own container."""

import logging
import signal
import time

import redis

from app.core.config import get_settings
from app.db import get_engine
from app.notify.bot import Bot
from app.marketdata.yahoo import YahooClient
from app.notify.telegram import TelegramClient, TelegramError

log = logging.getLogger("notifier")
_running = True


def _stop(*_):
    global _running
    _running = False


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    settings = get_settings()
    r = redis.Redis.from_url(settings.redis_url)

    if settings.telegram_bot_token is None:
        log.info("Telegram is not set up (no TELEGRAM_BOT_TOKEN in .env). Waiting.")
        r.set("telegram:state", "NOT_CONFIGURED")
        while _running:
            time.sleep(5)
        return

    bot = Bot(get_engine(), TelegramClient(settings.telegram_bot_token.get_secret_value()), r, prices=YahooClient(),
              risk_pct=float(settings.practice_risk_pct))
    while _running:
        try:
            bot.ensure_identity()
            r.set("telegram:state", "OK")
            break
        except TelegramError as exc:
            log.error("Telegram check failed: %s", exc)
            r.set("telegram:state", "TOKEN_REJECTED" if " 401 " in f" {exc} " else "UNREACHABLE")
            time.sleep(30)

    bot.announce_start()
    last_health = 0.0
    while _running:
        try:
            bot.beat()
            bot.handle_updates(timeout=20)  # waits up to 20 s for messages
            bot.refresh_code()
            if time.monotonic() - last_health >= 60:
                bot.watch_health()
                bot.watch_positions()
                bot.run_signals()
                last_health = time.monotonic()
            bot.send_pending()
            r.set("telegram:state", "OK")
        except TelegramError as exc:
            log.warning("Telegram error: %s", exc)
            r.set("telegram:state", "UNREACHABLE")
            time.sleep(10)
        except Exception:
            log.exception("notifier loop error")
            time.sleep(10)


if __name__ == "__main__":
    main()
