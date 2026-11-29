"""Smoke test against the real provider. Not run by default: `pytest -m live`."""

from datetime import UTC, datetime, timedelta

import pytest

from app.marketdata.yahoo import YahooClient

pytestmark = pytest.mark.live


@pytest.mark.parametrize("mic,symbol,currency", [("XSAU", "2222", "SAR"), ("XNAS", "AAPL", "USD")])
def test_live_daily_history(mic, symbol, currency):
    h = YahooClient().daily(mic, symbol, "1mo")
    assert h.currency == currency
    assert len(h.bars) >= 10
    assert h.bars[-1].ts < datetime.now(UTC)
    assert datetime.now(UTC) - h.bars[-1].ts < timedelta(days=10)
