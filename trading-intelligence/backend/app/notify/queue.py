"""Outgoing notification queue (the `notifications` table).

Any part of the system calls `enqueue`. The notifier sends pending rows. `dedup_key` is unique,
so the same alert is never queued twice (no duplicate messages, no alert storms).
"""

from __future__ import annotations

from sqlalchemy import Connection, text

MAX_ATTEMPTS = 5


def enqueue(conn: Connection, dedup_key: str, body: str, channel: str = "telegram") -> bool:
    """Returns True if queued, False if an identical alert was already queued."""
    row = conn.execute(
        text(
            "INSERT INTO notifications (channel, dedup_key, body) VALUES (:c, :k, :b) "
            "ON CONFLICT (dedup_key) DO NOTHING RETURNING id"
        ),
        {"c": channel, "k": dedup_key[:200], "b": body},
    ).first()
    return row is not None


def pending(conn: Connection, limit: int = 20) -> list[dict]:
    rows = conn.execute(
        text(
            "SELECT id, body FROM notifications WHERE status = 'PENDING' AND channel = 'telegram' "
            "ORDER BY created_at LIMIT :n"
        ),
        {"n": limit},
    ).mappings()
    return [dict(r) for r in rows]


def mark_sent(conn: Connection, nid: int) -> None:
    conn.execute(text("UPDATE notifications SET status='SENT', sent_at=now(), attempts=attempts+1 WHERE id=:i"), {"i": nid})


def mark_failed(conn: Connection, nid: int, error: str) -> None:
    conn.execute(
        text(
            "UPDATE notifications SET attempts = attempts + 1, error = :e, "
            "status = CASE WHEN attempts + 1 >= :m THEN 'FAILED' ELSE 'PENDING' END WHERE id = :i"
        ),
        {"i": nid, "e": error[:300], "m": MAX_ATTEMPTS},
    )
