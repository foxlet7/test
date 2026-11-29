"""Collector end-to-end against the throwaway test database, with recorded provider responses."""

import json
import os
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from sqlalchemy import text

from app.db import get_engine
from app.marketdata.collector import Collector
from app.marketdata.yahoo import YahooClient

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif("DATABASE_URL" not in os.environ, reason="needs running stack"),
]

FX = Path(__file__).parent.parent / "fixtures"
SA = json.loads((FX / "yahoo_2222SR_1mo.json").read_text())
US = json.loads((FX / "yahoo_AAPL_2y.json").read_text())
NOW = datetime(2026, 11, 29, 11, 0, tzinfo=UTC)  # Sunday, Saudi session in progress


def handler(req: httpx.Request) -> httpx.Response:
    sym = req.url.path.rsplit("/", 1)[-1]
    if sym == "2222.SR":
        return httpx.Response(200, json=SA)
    if sym == "AAPL":
        return httpx.Response(200, json=US)
    return httpx.Response(404)


@pytest.fixture
def collector(monkeypatch):
    # Limit the seed universe to the two recorded symbols.
    from app.marketdata import collector as mod

    monkeypatch.setattr(
        mod, "seed_entries",
        lambda: [{"market": "SA", "symbol": "2222", "type": "EQUITY", "benchmark": False},
                 {"market": "US", "symbol": "AAPL", "type": "EQUITY", "benchmark": False}],
    )
    client = YahooClient(httpx.Client(transport=httpx.MockTransport(handler)), min_interval_s=0, sleep=lambda s: None)
    return Collector(get_engine(), client, now=lambda: NOW)


def count(sql, **p):
    with get_engine().connect() as c:
        return c.execute(text(sql), p).scalar()


def test_seed_daily_idempotent_and_health(collector):
    assert collector.seed_universe().status == "UP"
    assert count("SELECT exchange_mic FROM securities WHERE symbol='AAPL'") == "XNAS"
    assert count("SELECT name_en FROM securities WHERE symbol='2222'") == "Saudi Arabian Oil Company"

    sa = collector.update_daily("SA")
    us = collector.update_daily("US")
    assert sa.status == us.status == "UP"
    n_sa = count("SELECT count(*) FROM candles c JOIN securities s ON s.id=c.security_id WHERE s.symbol='2222'")
    n_us = count("SELECT count(*) FROM candles c JOIN securities s ON s.id=c.security_id WHERE s.symbol='AAPL'")
    # 22 rows returned: today's unfinished bar is not stored, and the provider sent an empty row
    # for Sun 15 Nov 2026 (a real trading day), which must be skipped and reported as a gap.
    assert n_sa == 20
    assert count(
        "SELECT count(*) FROM data_quality_events d JOIN securities s ON s.id=d.security_id "
        "WHERE s.symbol='2222' AND d.check_name='MISSING_BARS' AND d.detail LIKE '%2026-11-15%'"
    ) == 1
    assert n_us > 450

    # Today's partial Saudi bar must not exist.
    assert count(
        "SELECT count(*) FROM candles c JOIN securities s ON s.id=c.security_id "
        "WHERE s.symbol='2222' AND (c.ts AT TIME ZONE 'Asia/Riyadh')::date = '2026-11-29'"
    ) == 0

    # Running again changes nothing (already complete up to the last finished session).
    again = collector.update_daily("US")
    assert again.bars_written == 0
    assert count("SELECT count(*) FROM corporate_actions WHERE type='DIVIDEND'") >= 1
    assert count("SELECT status FROM provider_health ORDER BY ts DESC LIMIT 1") == "UP"


def test_quotes_only_during_session(collector):
    collector.seed_universe()
    assert collector.poll_quotes("US").ok == 0  # Sunday: US closed, nothing polled
    res = collector.poll_quotes("SA")  # Saudi open
    assert res.ok == 1
    assert count("SELECT count(*) FROM quotes") >= 1
    assert count("SELECT bool_and(is_delayed) FROM quotes") is True


def test_provider_down_is_recorded(monkeypatch, collector):
    collector.seed_universe()
    collector.client = YahooClient(
        httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(503))),
        min_interval_s=0, max_retries=1, sleep=lambda s: None,
    )
    res = collector.poll_quotes("SA")
    assert res.status == "DOWN"
    assert count("SELECT status FROM provider_health ORDER BY ts DESC LIMIT 1") == "DOWN"


def test_one_bad_symbol_does_not_block_others(collector):
    """A non-JSON reply (e.g. an HTML page) for one symbol must not stop the rest."""
    collector.seed_universe()

    def flaky(req):
        if req.url.path.endswith("/2222.SR"):
            return httpx.Response(200, text="<html>consent page</html>")
        return handler(req)

    beats = []
    collector.client = YahooClient(httpx.Client(transport=httpx.MockTransport(flaky)), min_interval_s=0, sleep=lambda s: None)
    collector.heartbeat = lambda: beats.append(1)
    res = collector.poll_quotes("SA")
    assert res.failed == 1 and "not JSON" in res.errors[0]
    assert beats  # heartbeat kept going during the job


def test_unexpected_exception_is_isolated(collector, monkeypatch):
    collector.seed_universe()
    calls = []

    def boom(sec, target_day, now, res):
        calls.append(sec["symbol"])
        raise RuntimeError("unexpected")

    monkeypatch.setattr(collector, "_update_one", boom)
    from datetime import datetime as dt, UTC as utc
    collector.now = lambda: dt(2026, 11, 30, 23, 0, tzinfo=utc)
    res = collector.update_daily("US")
    assert res.failed == len(calls) >= 1 and res.status == "DOWN"  # every symbol attempted, none blocked
