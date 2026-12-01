"""The investor's real holdings, built only from trades the investor reports.

Each reported trade writes a manual_executions row and BUY/SELL (+ FEE) ledger events. The ledger
is append-only: `undo_last` adds CORRECTION events instead of deleting. Positions are always
recomputed from the ledger (average-cost method, fees included in cost).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Connection, text


class TradeError(ValueError):
    pass


@dataclass
class Position:
    security_id: int
    mic: str
    symbol: str
    name: str | None
    currency: str
    qty: Decimal
    avg_cost: Decimal  # per share, fees included
    cost_basis: Decimal
    realized_pnl: Decimal
    opened_at: datetime | None = None  # when the current holding started (qty went from 0 to > 0)


def real_account(conn: Connection, currency: str) -> int:
    acct = conn.execute(
        text("SELECT id FROM accounts WHERE kind = 'REAL' AND currency = :c ORDER BY id LIMIT 1"), {"c": currency}
    ).scalar()
    if acct is None:
        raise TradeError(f"No real account for {currency}")
    return acct


def _events(conn: Connection) -> list:
    return list(
        conn.execute(
            text(
                """
                SELECT l.id, l.ts, l.type, l.security_id, l.qty, l.price, l.amount, l.ref_event_id,
                       s.exchange_mic AS mic, s.symbol, s.name_en AS name, s.currency
                FROM ledger_events l
                JOIN accounts a ON a.id = l.account_id AND a.kind = 'REAL'
                LEFT JOIN securities s ON s.id = l.security_id
                ORDER BY l.ts, l.id
                """
            )
        )
    )


def positions(conn: Connection, include_closed: bool = False) -> list[Position]:
    evs = _events(conn)
    corrected = {e.ref_event_id for e in evs if e.type == "CORRECTION"}
    fee_of: dict[int, Decimal] = {}
    for e in evs:
        if e.type == "FEE" and e.id not in corrected and e.ref_event_id:
            fee_of[e.ref_event_id] = fee_of.get(e.ref_event_id, Decimal(0)) + (-e.amount)
    book: dict[int, Position] = {}
    for e in evs:
        if e.type not in ("BUY", "SELL") or e.id in corrected:
            continue
        p = book.setdefault(
            e.security_id,
            Position(e.security_id, e.mic, e.symbol, e.name, e.currency, Decimal(0), Decimal(0), Decimal(0), Decimal(0)),
        )
        fee = fee_of.get(e.id, Decimal(0))
        if e.type == "BUY":
            if p.qty == 0:
                p.opened_at = e.ts
            p.cost_basis += e.qty * e.price + fee
            p.qty += e.qty
        else:
            avg = p.cost_basis / p.qty if p.qty else Decimal(0)
            p.realized_pnl += e.qty * e.price - fee - e.qty * avg
            p.cost_basis -= e.qty * avg
            p.qty -= e.qty
        p.avg_cost = (p.cost_basis / p.qty) if p.qty else Decimal(0)
    out = [p for p in book.values() if include_closed or p.qty > 0]
    return sorted(out, key=lambda p: p.symbol)


def held_qty(conn: Connection, security_id: int) -> Decimal:
    for p in positions(conn):
        if p.security_id == security_id:
            return p.qty
    return Decimal(0)


def record_trade(
    conn: Connection,
    security_id: int,
    currency: str,
    side: str,
    qty: Decimal,
    price: Decimal,
    fee: Decimal,
    executed_at: datetime,
    note: str | None = None,
) -> int:
    if side not in ("BUY", "SELL"):
        raise TradeError("side must be BUY or SELL")
    if qty <= 0 or price <= 0 or fee < 0:
        raise TradeError("Quantity and price must be above zero, and the fee cannot be negative.")
    if side == "SELL":
        held = held_qty(conn, security_id)
        if qty > held:
            raise TradeError(f"You only hold {held.normalize():f} shares, so you cannot sell {qty.normalize():f} (no short selling).")
    acct = real_account(conn, currency)
    conn.execute(
        text(
            "INSERT INTO manual_executions (account_id, side, qty, price, fees, currency, executed_at, note) "
            "VALUES (:a, :s, :q, :p, :f, :c, :t, :n)"
        ),
        {"a": acct, "s": side, "q": qty, "p": price, "f": fee, "c": currency, "t": executed_at, "n": note},
    )
    amount = -(qty * price) if side == "BUY" else qty * price
    trade_id = conn.execute(
        text(
            "INSERT INTO ledger_events (account_id, ts, type, security_id, qty, price, amount, currency, note) "
            "VALUES (:a, :t, :s, :sec, :q, :p, :amt, :c, :n) RETURNING id"
        ),
        {"a": acct, "t": executed_at, "s": side, "sec": security_id, "q": qty, "p": price, "amt": amount, "c": currency, "n": note},
    ).scalar_one()
    if fee > 0:
        fee_id = conn.execute(
            text(
                "INSERT INTO ledger_events (account_id, ts, type, security_id, amount, currency, ref_event_id, note) "
                "VALUES (:a, :t, 'FEE', :sec, :amt, :c, :ref, 'broker fee') RETURNING id"
            ),
            {"a": acct, "t": executed_at, "sec": security_id, "amt": -fee, "c": currency, "ref": trade_id},
        ).scalar_one()
        conn.execute(
            text("INSERT INTO fees (ledger_event_id, kind, amount, currency) VALUES (:l, 'COMMISSION', :f, :c)"),
            {"l": fee_id, "f": fee, "c": currency},
        )
    conn.execute(
        text("INSERT INTO audit_log (actor, action, entity, after) VALUES ('investor', 'TRADE_RECORDED', 'ledger_events', "
             "jsonb_build_object('ledger_event_id', CAST(:id AS bigint), 'side', CAST(:s AS text)))"),
        {"id": trade_id, "s": side},
    )
    return trade_id


def undo_last(conn: Connection, now: datetime) -> dict | None:
    """Reverse the most recent reported trade (and its fee) with CORRECTION events."""
    evs = _events(conn)
    corrected = {e.ref_event_id for e in evs if e.type == "CORRECTION"}
    trades = [e for e in evs if e.type in ("BUY", "SELL") and e.id not in corrected]
    if not trades:
        return None
    last = max(trades, key=lambda e: e.id)
    linked = [e for e in evs if e.type == "FEE" and e.ref_event_id == last.id and e.id not in corrected]
    for e in [last, *linked]:
        acct = conn.execute(text("SELECT account_id FROM ledger_events WHERE id = :i"), {"i": e.id}).scalar_one()
        conn.execute(
            text(
                "INSERT INTO ledger_events (account_id, ts, type, security_id, amount, currency, ref_event_id, note) "
                "VALUES (:a, :t, 'CORRECTION', :sec, :amt, :c, :ref, 'undo by investor')"
            ),
            {"a": acct, "t": now, "sec": e.security_id, "amt": -e.amount, "c": e.currency, "ref": e.id},
        )
    conn.execute(
        text("INSERT INTO audit_log (actor, action, entity, after) VALUES ('investor', 'TRADE_UNDONE', 'ledger_events', "
             "jsonb_build_object('ledger_event_id', CAST(:id AS bigint)))"),
        {"id": last.id},
    )
    return {"side": last.type, "symbol": last.symbol, "qty": last.qty, "price": last.price, "currency": last.currency}
