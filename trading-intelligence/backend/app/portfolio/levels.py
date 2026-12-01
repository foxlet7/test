"""Stop-loss and target levels the investor sets on a holding, and the latest price lookup."""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import Connection, text


def set_level(conn: Connection, security_id: int, kind: str, price: Decimal | None, now: datetime | None = None) -> None:
    """Replace the active level of this kind. price=None just removes it."""
    conn.execute(
        text(
            "UPDATE position_levels SET cancelled_at = now() "
            "WHERE security_id = :s AND kind = :k AND triggered_at IS NULL AND cancelled_at IS NULL"
        ),
        {"s": security_id, "k": kind},
    )
    if price is not None:
        conn.execute(
            text("INSERT INTO position_levels (security_id, kind, price, created_at) VALUES (:s, :k, :p, COALESCE(:t, now()))"),
            {"s": security_id, "k": kind, "p": price, "t": now},
        )


def active_levels(conn: Connection) -> dict[int, dict[str, dict]]:
    out: dict[int, dict[str, dict]] = {}
    for r in conn.execute(
        text(
            "SELECT id, security_id, kind, price, created_at FROM position_levels "
            "WHERE triggered_at IS NULL AND cancelled_at IS NULL"
        )
    ).mappings():
        out.setdefault(r["security_id"], {})[r["kind"]] = dict(r)
    return out


def mark_triggered(conn: Connection, level_id: int, price: Decimal) -> None:
    conn.execute(
        text("UPDATE position_levels SET triggered_at = now(), trigger_price = :p WHERE id = :i"),
        {"i": level_id, "p": price},
    )


def latest_price(conn: Connection, security_id: int, now: datetime) -> dict | None:
    """Most recent live quote from today if any, else the last daily close; plus the previous close."""
    q = conn.execute(
        text("SELECT last, ts FROM quotes WHERE security_id = :s AND ts > :since ORDER BY ts DESC LIMIT 1"),
        {"s": security_id, "since": now - timedelta(hours=12)},
    ).first()
    closes = conn.execute(
        text(
            "SELECT close, ts FROM candles WHERE security_id = :s AND interval = '1d' AND quality <> 'SUSPECT' "
            "ORDER BY ts DESC LIMIT 2"
        ),
        {"s": security_id},
    ).all()
    if q is None and not closes:
        return None
    if q is not None and closes and closes[0].ts >= q.ts:
        q = None  # the session's official close is stored: prefer it over the last intraday quote
    if q is not None:
        # The live quote belongs to a session after the last stored close.
        prev = closes[0].close if closes else None
        return {"price": q.last, "ts": q.ts, "kind": "live", "prev_close": prev}
    return {
        "price": closes[0].close,
        "ts": closes[0].ts,
        "kind": "close",
        "prev_close": closes[1].close if len(closes) > 1 else None,
    }
