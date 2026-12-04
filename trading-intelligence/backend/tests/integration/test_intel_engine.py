"""Investment engine end to end on a synthetic US universe."""

import os
from datetime import UTC, date, datetime
from decimal import Decimal

import numpy as np
import pandas as pd
import pytest
from sqlalchemy import text

from app.db import get_engine
from app.intel.engine import IntelEngine
from app.intel.features import Universe, _enrich
from app.marketdata import calendars
from app.portfolio import ledger

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif("DATABASE_URL" not in os.environ, reason="needs running stack"),
]


def frame(days, closes, vol=1e6):
    c = np.asarray(closes, dtype=float)
    return _enrich(pd.DataFrame({"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": vol}, index=days))


@pytest.fixture
def setup():
    eng = get_engine()
    ids = {}
    with eng.begin() as c:
        for sym in ("UPA", "UPB", "DOWNH", "FLATC"):
            ids[sym] = c.execute(text(
                "INSERT INTO securities (exchange_mic, symbol, name_en, currency, sector) VALUES ('XNAS', :s, :s, 'USD', :sec) "
                "ON CONFLICT (exchange_mic, symbol) DO UPDATE SET name_en = EXCLUDED.name_en RETURNING id"),
                {"s": sym, "sec": "Tech" if sym != "UPB" else "Health"}).scalar_one()
    days = [s.day for s in calendars.sessions_between("XNYS", date(2025, 1, 1), date(2026, 11, 30))]
    n = len(days)
    rng = np.random.default_rng(3)
    up = lambda a, b: np.linspace(a, b, n) * (1 + rng.normal(0, 0.003, n))  # noqa: E731
    prices = {"UPA": frame(days, up(50, 100)), "UPB": frame(days, up(40, 70)),
              "DOWNH": frame(days, list(np.linspace(100, 120, n - 120)) + list(np.linspace(118, 70, 120))),
              "FLATC": frame(days, 50 + rng.normal(0, 0.5, n))}
    meta = pd.DataFrame([{"symbol": s, "id": ids[s], "mic": "XNAS", "name": s, "currency": "USD",
                          "sector": "Tech" if s != "UPB" else "Health", "type": "EQUITY", "benchmark": False, "added_by": "seed"}
                         for s in prices]).set_index("symbol")
    u = Universe("US", prices, meta, frame(days, up(400, 600)))
    with eng.begin() as c:
        c.execute(text("DELETE FROM practice_positions"))
        if ledger.held_qty(c, ids["DOWNH"]) == 0:
            ledger.record_trade(c, ids["DOWNH"], "USD", "BUY", Decimal(2), Decimal(110), Decimal("2.07"),
                                datetime(2026, 6, 1, tzinfo=UTC))
    clock = {"now": datetime(2026, 11, 30, 23, 30, tzinfo=UTC)}  # Mon close + 2.5 h
    return IntelEngine(eng, lambda: clock["now"], loader=lambda m, since: u), ids


def test_daily_run_journal_brief_and_sell(setup):
    eng, ids = setup
    res = eng.run("US")
    assert "analysed" in res
    assert eng.run("US") == "already analysed"  # once per session
    with get_engine().connect() as c:
        rows = dict(c.execute(text("SELECT s.symbol, d.decision FROM decisions d JOIN securities s ON s.id = d.security_id "
                                   "WHERE d.session = '2026-11-30' AND d.market = 'US'")).all())
        brief = c.execute(text("SELECT body FROM notifications WHERE dedup_key = 'intel:brief:US:2026-11-30'")).scalar()
        separate = c.execute(text("SELECT count(*) FROM notifications WHERE dedup_key LIKE 'intel:US:2026-11-30:%'")).scalar()
    assert rows["DOWNH"] in ("SELL", "REDUCE")  # the held stock broke its trend
    assert rows["UPA"] in ("STRONG_BUY", "BUY", "WATCH")
    assert brief and "daily summary" in brief and "DOWNH" in brief
    assert separate == 0  # simple mode: one summary, no separate messages
    assert "To do today" in brief and ("Sell 2 shares of DOWNH" in brief or "Sell 1 share of DOWNH" in brief)
    with pytest.raises(Exception):  # the journal is append-only
        with get_engine().begin() as c:
            c.execute(text("UPDATE decisions SET decision = 'BUY'"))


def test_analyze_symbol(setup):
    eng, ids = setup
    out = eng.analyze_symbol("UPA")
    assert "UPA" in out and "Rating" in out
    assert "not in the analysed universe" in eng.analyze_symbol("ZZZZ")


def test_invalidation_leaves_room_for_normal_volatility(setup):
    eng, ids = setup
    df, mv, pf, decs = eng.analyse("US")
    assert ((df["invalidation"] <= df["price"] - 2 * df["atr14"] + 1e-9)).all()
    for s, d in decs.items():
        if d.invalidation:
            assert d.invalidation < df.loc[s, "price"]


def test_find_by_name(setup):
    eng, ids = setup
    assert eng.find("upa")[0] == "UPA"  # code, any case
    with get_engine().begin() as c:
        c.execute(text("UPDATE securities SET name_en = 'Upward Alpha Holdings' WHERE symbol = 'UPA'"))
    assert eng.find("upward alpha")[0] == "UPA"  # by company name
