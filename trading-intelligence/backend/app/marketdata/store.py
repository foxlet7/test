"""Database access for market data."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import Connection, text

from app.marketdata.types import Bar, CorporateAction, Quote
from app.marketdata.validate import Issue


def upsert_security(conn: Connection, mic: str, symbol: str, name: str | None, currency: str,
                    instrument_type: str, is_benchmark: bool) -> int:
    return conn.execute(
        text(
            """
            INSERT INTO securities (exchange_mic, symbol, name_en, currency, instrument_type, is_benchmark, verified_at)
            VALUES (:mic, :sym, :name, :cur, :typ, :bm, now())
            ON CONFLICT (exchange_mic, symbol) DO UPDATE
              SET name_en = EXCLUDED.name_en, currency = EXCLUDED.currency,
                  instrument_type = EXCLUDED.instrument_type, is_benchmark = EXCLUDED.is_benchmark,
                  verified_at = now(), active = true
            RETURNING id
            """
        ),
        {"mic": mic, "sym": symbol, "name": name, "cur": currency, "typ": instrument_type, "bm": is_benchmark},
    ).scalar_one()


def verified_symbols(conn: Connection) -> set[str]:
    return set(conn.execute(text("SELECT symbol FROM securities WHERE verified_at IS NOT NULL")).scalars())


def active_securities(conn: Connection, mics: tuple[str, ...]) -> list[dict]:
    rows = conn.execute(
        text(
            "SELECT id, exchange_mic AS mic, symbol, currency FROM securities "
            "WHERE active AND exchange_mic = ANY(:mics) ORDER BY id"
        ),
        {"mics": list(mics)},
    ).mappings()
    return [dict(r) for r in rows]


def last_daily(conn: Connection, sid: int, source: str) -> tuple[date, Decimal] | None:
    row = conn.execute(
        text(
            """
            SELECT (c.ts AT TIME ZONE e.tz)::date AS d, c.close
            FROM candles c JOIN securities s ON s.id = c.security_id JOIN exchanges e ON e.mic = s.exchange_mic
            WHERE c.security_id = :sid AND c.interval = '1d' AND c.source = :src AND NOT c.adjusted
            ORDER BY c.ts DESC LIMIT 1
            """
        ),
        {"sid": sid, "src": source},
    ).first()
    return (row.d, row.close) if row else None


def close_before(conn: Connection, sid: int, source: str, day: date) -> Decimal | None:
    return conn.execute(
        text(
            """
            SELECT c.close FROM candles c JOIN securities s ON s.id = c.security_id
            JOIN exchanges e ON e.mic = s.exchange_mic
            WHERE c.security_id = :sid AND c.interval = '1d' AND c.source = :src AND NOT c.adjusted
              AND (c.ts AT TIME ZONE e.tz)::date < :d
            ORDER BY c.ts DESC LIMIT 1
            """
        ),
        {"sid": sid, "src": source, "d": day},
    ).scalar()


def stored_sessions(conn: Connection, sid: int, source: str, start: date, end: date) -> set[date]:
    return set(
        conn.execute(
            text(
                """
                SELECT (c.ts AT TIME ZONE e.tz)::date FROM candles c
                JOIN securities s ON s.id = c.security_id JOIN exchanges e ON e.mic = s.exchange_mic
                WHERE c.security_id = :sid AND c.interval = '1d' AND c.source = :src AND NOT c.adjusted
                  AND (c.ts AT TIME ZONE e.tz)::date BETWEEN :a AND :b
                """
            ),
            {"sid": sid, "src": source, "a": start, "b": end},
        ).scalars()
    )


def upsert_bars(conn: Connection, sid: int, bars: list[Bar], source: str) -> int:
    """Idempotent. A re-delivered bar with changed values (provider correction) is updated."""
    if not bars:
        return 0
    params = [
        {"sid": sid, "ts": b.ts, "o": b.open, "h": b.high, "l": b.low, "c": b.close, "v": b.volume,
         "src": source, "q": b.quality}
        for b in bars
    ]
    result = conn.execute(
        text(
            """
            INSERT INTO candles (security_id, interval, ts, open, high, low, close, volume, adjusted,
                                 source, event_ts, is_delayed, quality)
            VALUES (:sid, '1d', :ts, :o, :h, :l, :c, :v, false, :src, :ts, false, :q)
            ON CONFLICT (security_id, interval, ts, source, adjusted) DO UPDATE
              SET open = EXCLUDED.open, high = EXCLUDED.high, low = EXCLUDED.low, close = EXCLUDED.close,
                  volume = EXCLUDED.volume, quality = EXCLUDED.quality, received_ts = now()
              WHERE (candles.open, candles.high, candles.low, candles.close, candles.volume, candles.quality)
                IS DISTINCT FROM (EXCLUDED.open, EXCLUDED.high, EXCLUDED.low, EXCLUDED.close,
                                  EXCLUDED.volume, EXCLUDED.quality)
            """
        ),
        params,
    )
    return result.rowcount


def upsert_actions(conn: Connection, sid: int, actions: list[CorporateAction], currency: str, source: str) -> None:
    for a in actions:
        conn.execute(
            text(
                """
                INSERT INTO corporate_actions (security_id, type, ex_date, ratio, amount, currency, source)
                VALUES (:sid, :t, :d, :r, :a, :cur, :src)
                ON CONFLICT (security_id, type, ex_date, source) DO NOTHING
                """
            ),
            {"sid": sid, "t": a.type, "d": a.ex_date, "r": a.ratio, "a": a.amount, "cur": currency, "src": source},
        )


def insert_quote(conn: Connection, sid: int, q: Quote, source: str) -> None:
    conn.execute(
        text(
            """
            INSERT INTO quotes (security_id, ts, last, source, received_ts, is_delayed, quality)
            VALUES (:sid, :ts, :last, :src, :rts, :dl, 'UNVERIFIED')
            ON CONFLICT (security_id, ts, source) DO NOTHING
            """
        ),
        {"sid": sid, "ts": q.ts, "last": q.last, "src": source, "rts": q.received_ts, "dl": q.is_delayed},
    )


def record_issues(conn: Connection, sid: int | None, issues: list[Issue], source: str) -> None:
    for i in issues:
        conn.execute(
            text(
                "INSERT INTO data_quality_events (security_id, source, check_name, severity, session, detail) "
                "VALUES (:sid, :src, :c, :sev, :d, :det)"
            ),
            {"sid": sid, "src": source, "c": i.check, "sev": i.severity, "d": i.session, "det": i.detail[:500]},
        )


def record_health(conn: Connection, provider: str, status: str, latency_ms: int | None, error: str | None) -> None:
    conn.execute(
        text(
            "INSERT INTO provider_health (provider_id, ts, status, latency_ms, error_code) "
            "SELECT id, clock_timestamp(), :st, :lat, :err FROM providers WHERE name = :p"
        ),
        {"p": provider, "st": status, "lat": latency_ms, "err": (error or "")[:200] or None},
    )


def securities_without_history(conn: Connection) -> list[dict]:
    rows = conn.execute(
        text(
            "SELECT s.id, s.exchange_mic AS mic, s.symbol, s.currency FROM securities s WHERE s.active "
            "AND NOT EXISTS (SELECT 1 FROM candles c WHERE c.security_id = s.id AND c.interval = '1d') ORDER BY s.id"
        )
    ).mappings()
    return [dict(r) for r in rows]
