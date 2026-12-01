"""Recommendation engine end to end on synthetic Saudi data: BUY, no duplicates, fill, stop raise, SELL."""

import os
from datetime import UTC, date, datetime

import numpy as np
import pandas as pd
import pytest
from sqlalchemy import text

from app.db import get_engine
from app.marketdata import calendars
from app.signals.engine import ENABLED, SignalEngine

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif("DATABASE_URL" not in os.environ, reason="needs running stack"),
]

SETUP = ENABLED[0]


def sessions(n_back, last):
    return [s.day for s in calendars.sessions_between("XSAU", date(2024, 1, 1), last)][-n_back:]


def frame(days, closes):
    c = np.array(closes, dtype=float)
    return pd.DataFrame({"open": c, "high": c * 1.005, "low": c * 0.995, "close": c, "volume": 5e6}, index=days)


class Loader:
    def __init__(self):
        self.data = {}

    def __call__(self, market):
        idx = sorted({d for df in self.data.values() for d in df.index})
        return dict(self.data), pd.Series(True, index=idx)


@pytest.fixture
def world():
    eng = get_engine()
    with eng.begin() as c:
        for sym in ("TBRK", "TFLAT"):
            c.execute(text("INSERT INTO securities (exchange_mic, symbol, name_en, currency) VALUES ('XSAU', :s, :n, 'SAR') "
                           "ON CONFLICT DO NOTHING"), {"s": sym, "n": f"Test {sym}"})
        c.execute(text("DELETE FROM practice_positions"))
        c.execute(text("DELETE FROM scan_outcomes"))
    days = sessions(260, date(2026, 11, 30))
    rng = np.random.default_rng(7)
    up = np.linspace(30, 40, 259) + rng.normal(0, 0.05, 259)
    loader = Loader()
    loader.data = {
        "TBRK": frame(days, list(up) + [41.0]),  # new 100-day high on the last day
        "TFLAT": frame(days, list(np.linspace(40, 30, 260))),  # downtrend
    }
    clock = {"now": datetime(2026, 11, 30, 13, 30, tzinfo=UTC)}  # Mon, 16:30 Riyadh
    return SignalEngine(eng, lambda: clock["now"], loader=loader), loader, clock, days


def msgs(prefix):
    with get_engine().connect() as c:
        return [r.body for r in c.execute(text("SELECT body FROM notifications WHERE dedup_key LIKE :p ORDER BY id"),
                                          {"p": prefix + "%"})]


def test_buy_then_fill_raise_and_sell(world):
    eng, loader, clock, days = world
    assert eng.scan(SETUP) == "1 recommendation(s)"
    assert eng.scan(SETUP) == "already scanned"  # never twice for the same session
    buy = msgs("signal:1130-TBRK")
    assert len(buy) == 1 and "BUY idea #1130-TBRK" in buy[0] and "practice" in buy[0]
    with get_engine().connect() as c:
        sig = c.execute(text("SELECT * FROM signals WHERE signal_id='1130-TBRK'")).mappings().one()
    assert sig["mode"] == "PAPER" and float(sig["max_loss"]) <= 5000 * 0.005 + 1e-6
    assert float(sig["entry_high"]) == pytest.approx(41.82) and float(sig["stop"]) < float(sig["entry_high"])

    # Tue: opens below the limit -> practice fill. Then rises (stop raised), then collapses (SELL).
    nxt = [s.day for s in calendars.sessions_between("XSAU", date(2026, 12, 1), date(2026, 12, 10))]
    extra = frame(nxt[:4], [41.2, 43.0, 45.0, 30.0])
    loader.data["TBRK"] = pd.concat([loader.data["TBRK"], extra])
    clock["now"] = datetime(2026, 12, 7, 13, 30, tzinfo=UTC)
    eng.manage(SETUP)
    assert msgs("filled:1130-TBRK") and msgs("raise:1130-TBRK")
    sell = msgs("close:1130-TBRK")
    assert len(sell) == 1 and "SELL #1130-TBRK" in sell[0]
    with get_engine().connect() as c:
        pos = c.execute(text("SELECT * FROM practice_positions WHERE signal_id='1130-TBRK'")).mappings().one()
    assert pos["status"] == "CLOSED" and pos["exit_date"] == nxt[3]
    assert "Practice account" in eng.practice_text()


def test_no_trade_message_names_closest(world):
    eng, loader, clock, days = world
    loader.data["TBRK"] = frame(days, list(np.linspace(30, 40, 259)) + [39.8])  # still in an uptrend, just below its high
    assert eng.scan(SETUP) == "0 recommendation(s)"
    m = msgs("scan:S2_trend_breakout:SA:2026-11-30")
    assert m and "no trade today" in m[-1] and "TBRK" in m[-1]


def test_stale_data_never_recommends(world):
    eng, loader, clock, days = world
    t0 = datetime.now(UTC)
    loader.data = {k: v.iloc[:-1] for k, v in loader.data.items()}  # last session missing
    assert eng.scan(SETUP) == "waiting for data"
    clock["now"] = datetime(2026, 11, 30, 17, 0, tzinfo=UTC)  # 5 h after the close
    assert eng.scan(SETUP) == "stale"
    with get_engine().connect() as c:
        assert c.execute(text("SELECT count(*) FROM signals WHERE created_at >= :t"), {"t": t0}).scalar() == 0
