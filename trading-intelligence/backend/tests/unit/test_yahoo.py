"""Parsing tests use real responses recorded from the provider on 2026-11-29 (tests/fixtures)."""

import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import httpx
import pytest

from app.marketdata.yahoo import ProviderError, YahooClient, parse_daily, parse_quote, yahoo_symbol

FX = Path(__file__).parent.parent / "fixtures"


def load(name):
    return json.loads((FX / name).read_text())["chart"]["result"][0]


def test_symbol_mapping():
    assert yahoo_symbol("XSAU", "2222") == "2222.SR"
    assert yahoo_symbol("XNYS", "BRK.B") == "BRK-B"
    assert yahoo_symbol("XNAS", "AAPL") == "AAPL"


def test_saudi_partial_bar_is_never_stored():
    # Recorded during the Sunday 29 Nov 2026 session. That day's bar was still forming.
    during = datetime(2026, 11, 29, 11, 0, tzinfo=UTC)
    h = parse_daily("XSAU", "2222", load("yahoo_2222SR_1mo.json"), during)
    assert h.skipped_partial == 1
    assert h.bars[-1].session == date(2026, 11, 26)
    assert h.currency == "SAR"


def test_bar_becomes_storable_after_close_plus_buffer():
    after = datetime(2026, 11, 29, 12, 31, tzinfo=UTC)  # 15:31 Riyadh
    h = parse_daily("XSAU", "2222", load("yahoo_2222SR_1mo.json"), after)
    assert h.skipped_partial == 0 and h.bars[-1].session == date(2026, 11, 29)


def test_us_history_timestamps_are_session_closes():
    h = parse_daily("XNAS", "AAPL", load("yahoo_AAPL_2y.json"), datetime(2026, 11, 29, 12, tzinfo=UTC))
    assert len(h.bars) > 450
    last = h.bars[-1]
    assert last.session == date(2026, 11, 27)
    assert last.ts == datetime(2026, 11, 27, 18, 0, tzinfo=UTC)  # early close after Thanksgiving
    assert all(isinstance(b.close, Decimal) for b in h.bars)
    assert all(b.quality == "UNVERIFIED" for b in h.bars)
    assert any(a.type == "DIVIDEND" for a in h.actions)


def test_quote_freshness():
    res = load("yahoo_2222SR_1mo.json")
    market_time = datetime.fromtimestamp(res["meta"]["regularMarketTime"], UTC)
    q = parse_quote(res, market_time + timedelta(minutes=5))
    assert q.is_delayed is True
    assert q.freshness_ms == 5 * 60 * 1000


def _client(handler):
    sleeps = []
    c = YahooClient(httpx.Client(transport=httpx.MockTransport(handler)), min_interval_s=0, sleep=sleeps.append)
    return c, sleeps


def test_retries_on_429_with_retry_after_then_succeeds():
    body = json.loads((FX / "yahoo_2222SR_1mo.json").read_text())
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(429, headers={"Retry-After": "7"})
        return httpx.Response(200, json=body)

    c, sleeps = _client(handler)
    assert c.meta("XSAU", "2222")["currency"] == "SAR"
    assert calls["n"] == 3 and sleeps == [7.0, 7.0]


def test_gives_up_after_max_retries():
    c, sleeps = _client(lambda req: httpx.Response(503))
    with pytest.raises(ProviderError, match="after 4 retries"):
        c.meta("XNAS", "AAPL")
    assert len(sleeps) == 4 and sleeps == sorted(sleeps)  # exponential backoff grows


def test_not_found_is_not_retried():
    c, sleeps = _client(lambda req: httpx.Response(404))
    with pytest.raises(ProviderError, match="404"):
        c.meta("XNAS", "NOPE")
    assert sleeps == []


def test_provider_error_payload():
    c, _ = _client(lambda req: httpx.Response(200, json={"chart": {"result": None, "error": {"code": "Not Found"}}}))
    with pytest.raises(ProviderError):
        c.meta("XNAS", "NOPE")
