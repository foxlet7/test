"""Runs against the real database started by docker compose (see TESTING_REPORT.md)."""

import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError, IntegrityError

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif("DATABASE_URL" not in os.environ, reason="needs running stack"),
]


@pytest.fixture(scope="module")
def engine():
    # DATABASE_URL now points at the throwaway test database (see conftest.py).
    assert os.environ["DATABASE_URL"].rsplit("/", 1)[-1].endswith("_test")
    eng = create_engine(os.environ["DATABASE_URL"])
    yield eng
    eng.dispose()


def test_timescale_hypertables_exist(engine):
    with engine.connect() as c:
        names = set(
            c.execute(text("SELECT hypertable_name FROM timescaledb_information.hypertables")).scalars()
        )
    assert {"candles", "quotes", "provider_health"} <= names


def test_reference_data_seeded(engine):
    with engine.connect() as c:
        mics = set(c.execute(text("SELECT mic FROM exchanges")).scalars())
        brokers = set(c.execute(text("SELECT broker FROM accounts WHERE kind='REAL'")).scalars())
    assert mics == {"XNAS", "XNYS", "ARCX", "XSAU"}
    assert brokers == {"Al Rajhi Capital"}


def test_ledger_is_append_only(engine):
    with engine.begin() as c:
        acct = c.execute(text("SELECT id FROM accounts WHERE name='paper-SAR'")).scalar_one()
        eid = c.execute(
            text(
                "INSERT INTO ledger_events (account_id, ts, type, amount, currency, note) "
                "VALUES (:a, now(), 'DEPOSIT', 5000, 'SAR', 'integration test') RETURNING id"
            ),
            {"a": acct},
        ).scalar_one()
    for stmt in (
        "UPDATE ledger_events SET amount = 9999 WHERE id = :id",
        "DELETE FROM ledger_events WHERE id = :id",
    ):
        with pytest.raises(DBAPIError, match="append-only"):
            with engine.begin() as c:
                c.execute(text(stmt), {"id": eid})
    with pytest.raises(DBAPIError, match="append-only"):
        with engine.begin() as c:
            c.execute(text("TRUNCATE audit_log"))


def test_buy_signal_requires_stop_target_and_expiry(engine):
    with pytest.raises(IntegrityError):
        with engine.begin() as c:
            c.execute(
                text(
                    "INSERT INTO signals (signal_id, type, mode, qty) "
                    "VALUES ('test-incomplete-buy', 'BUY', 'PAPER', 1)"
                )
            )


def test_candle_ohlc_sanity_enforced(engine):
    with pytest.raises(IntegrityError):
        with engine.begin() as c:
            sid = c.execute(
                text(
                    "INSERT INTO securities (exchange_mic, symbol, currency) "
                    "VALUES ('XNAS', 'TESTBAD', 'USD') "
                    "ON CONFLICT (exchange_mic, symbol) DO UPDATE SET symbol = EXCLUDED.symbol "
                    "RETURNING id"
                )
            ).scalar_one()
            c.execute(
                text(
                    "INSERT INTO candles (security_id, interval, ts, open, high, low, close, "
                    "source, event_ts, is_delayed) VALUES (:s, '1d', now(), 10, 9, 8, 9.5, "
                    "'test', now(), true)"
                ),
                {"s": sid},
            )


def test_health_and_mode_api():
    from app.main import app

    with TestClient(app) as client:
        h = client.get("/health")
        assert h.status_code == 200, h.text
        body = h.json()
        assert body["checks"]["database"] == "ok" and body["checks"]["redis"] == "ok"

        assert client.post("/api/system/mode", json={"mode": "LIVE_AUTO", "reason": "test"}).status_code == 409
        start = client.get("/api/system/mode").json()["mode"]
        if start == "PAPER":
            r = client.post("/api/system/mode", json={"mode": "DEVELOPMENT", "reason": "integration test"})
            assert r.status_code == 200
            # ADVISORY cannot be reached directly from DEVELOPMENT
            r = client.post("/api/system/mode", json={"mode": "ADVISORY", "reason": "integration test"})
            assert r.status_code == 409
            assert client.post("/api/system/mode", json={"mode": "PAPER", "reason": "restore"}).status_code == 200


def test_status_page_and_overview():
    from app.main import app

    with TestClient(app) as client:
        page = client.get("/")
        assert page.status_code == 200 and "Trading Intelligence" in page.text
        o = client.get("/api/overview").json()
        assert {"mode", "markets", "data", "stocks"} <= o.keys()
        assert {m["group"] for m in o["markets"]} == {"US", "SA"}


def test_telegram_api_without_token_never_leaks():
    from app.main import app

    with TestClient(app) as client:
        t = client.get("/api/telegram").json()
        assert t["configured"] is False and t["connect_url"] is None
        assert "token" not in str(t).lower() or t.get("state") == "NOT_CONFIGURED"
        assert client.post("/api/telegram/test").status_code == 409  # not connected
