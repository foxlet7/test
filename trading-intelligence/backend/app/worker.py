"""Collector worker: runs continuously in its own container.

Every minute it checks:
- whether a market has completed a new session since the last run, and if so fills in daily history;
- whether a market is open, and if so refreshes quotes every 5 minutes.

On start it verifies the watch universe and catches up on anything missed while the laptop was off.
"""

import logging
import signal
import time
from datetime import UTC, datetime

import redis

from app.core.config import get_settings
from app.db import get_engine
from app.marketdata import calendars
from app.marketdata.collector import QUOTE_INTERVAL, Collector, due_for_daily
from app.marketdata.universe import MARKET_CALENDAR_MIC, MARKETS
from app.marketdata.yahoo import YahooClient
from app.intel.sec import SecClient, refresh as sec_refresh

log = logging.getLogger("worker")
HEARTBEAT_KEY = "heartbeat:collector"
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
    def beat() -> None:
        try:
            r.set(HEARTBEAT_KEY, datetime.now(UTC).isoformat(), ex=600)
        except Exception:
            log.warning("could not write heartbeat")

    collector = Collector(get_engine(), YahooClient(), heartbeat=beat)

    collector.seed_universe()
    last_daily: dict[str, object] = {}
    last_quotes: dict[str, datetime] = {}
    log.info("collector started")

    while _running:
        now = datetime.now(UTC)
        beat()
        try:
            collector.backfill_new()
        except Exception:
            log.exception("backfill of new securities failed")
        for market in MARKETS:
            try:
                if due_for_daily(market, last_daily, now):
                    res = collector.update_daily(market)
                    if res.status != "DOWN":
                        last_daily[market] = calendars.last_completed_session(MARKET_CALENDAR_MIC[market], now).day
                if market == "US" and r.get("sec:last") != now.date().isoformat().encode():
                    # Company financials and filings from the SEC (official, free), once a day.
                    try:
                        info = sec_refresh(get_engine(), SecClient(settings.sec_user_agent))
                        r.set("sec:last", now.date().isoformat())
                        log.info("SEC refresh: %s companies updated, missing %s", info["updated"], info["missing"][:10])
                    except Exception:
                        r.set("sec:last", now.date().isoformat())  # do not hammer the SEC: retry tomorrow
                        log.exception("SEC refresh failed (will retry tomorrow)")
                if now - last_quotes.get(market, datetime.min.replace(tzinfo=UTC)) >= QUOTE_INTERVAL:
                    collector.poll_quotes(market)
                    last_quotes[market] = now
            except Exception:  # keep the worker alive; the error is logged and health shows it
                log.exception("job failed for market %s", market)
        for _ in range(60):
            if not _running:
                break
            time.sleep(1)
    log.info("collector stopped")


if __name__ == "__main__":
    main()
