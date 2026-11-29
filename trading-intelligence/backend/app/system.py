"""System state: the operating mode, stored in the database and audit-logged."""

import json

from sqlalchemy import Connection, text

from app.core.modes import Mode, check_transition


def ensure_state(conn: Connection, initial_mode: Mode) -> None:
    conn.execute(
        text("INSERT INTO system_state (id, mode) VALUES (1, :m) ON CONFLICT (id) DO NOTHING"),
        {"m": initial_mode.value},
    )


def get_mode(conn: Connection) -> Mode:
    return Mode(conn.execute(text("SELECT mode FROM system_state WHERE id = 1")).scalar_one())


def set_mode(conn: Connection, target: Mode, actor: str, reason: str) -> Mode:
    current = Mode(
        conn.execute(text("SELECT mode FROM system_state WHERE id = 1 FOR UPDATE")).scalar_one()
    )
    check_transition(current, target)
    if current == target:
        return current
    conn.execute(
        text("UPDATE system_state SET mode = :m, updated_at = now() WHERE id = 1"),
        {"m": target.value},
    )
    conn.execute(
        text(
            "INSERT INTO audit_log (actor, action, entity, before, after) "
            "VALUES (:actor, 'MODE_CHANGE', 'system_state', CAST(:b AS jsonb), CAST(:a AS jsonb))"
        ),
        {
            "actor": actor,
            "b": json.dumps({"mode": current.value}),
            "a": json.dumps({"mode": target.value, "reason": reason}),
        },
    )
    return target
