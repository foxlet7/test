"""Hard risk engine for recommendations. Pure functions: no I/O, no AI. Cannot be overridden.

See docs/RISK_POLICY.md. Every rejection returns a reason that is logged and shown.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

RISK_PCT_DEFAULT = 0.005
RISK_PCT_CEILING = 0.01  # investor may raise risk up to this, never above
MAX_POSITIONS = 2
MAX_NOTIONAL_PCT = 0.5


@dataclass(frozen=True)
class Decision:
    approved: bool
    reason: str
    qty: int = 0
    capital: float = 0.0
    max_loss: float = 0.0
    fees_round_trip: float = 0.0
    expected_net: float = 0.0


def size_position(
    *,
    equity: float,
    cash: float,
    open_positions: int,
    entry_high: float,
    stop: float,
    fee: callable,
    risk_pct: float = RISK_PCT_DEFAULT,
    edge_r: float,
) -> Decision:
    """Size a long position so that a stop-out costs at most `risk_pct` of equity, fees included.

    `entry_high` is the highest price the investor may pay (the worst case for risk).
    `edge_r` is the conservative expected result per trade in R from the backtest (lower 95% bound).
    """
    if open_positions >= MAX_POSITIONS:
        return Decision(False, f"already {open_positions} open positions (maximum {MAX_POSITIONS})")
    if not (0 < risk_pct <= RISK_PCT_CEILING):
        return Decision(False, f"risk setting {risk_pct:.2%} outside the allowed 0–{RISK_PCT_CEILING:.0%}")
    per_share = entry_high - stop
    if per_share <= 0:
        return Decision(False, "stop is not below the entry price")
    budget = equity * risk_pct
    qty = math.floor(budget / per_share)
    qty = min(qty, math.floor(equity * MAX_NOTIONAL_PCT / entry_high))
    # Shrink until loss at the stop *including both fees* fits the budget and the cash covers it.
    while qty > 0:
        fees = fee(qty, entry_high) + fee(qty, stop)
        if qty * per_share + fees <= budget and qty * entry_high + fee(qty, entry_high) <= cash:
            break
        qty -= 1
    if qty < 1:
        return Decision(False, f"one share risks more than the {budget:.2f} budget (or not enough cash)")
    fees = fee(qty, entry_high) + fee(qty, stop)
    risk_amount = qty * per_share
    expected = edge_r * risk_amount - fees
    if expected <= 0:
        return Decision(False, f"fees ({fees:.2f}) would eat the expected gain ({edge_r * risk_amount:.2f})")
    return Decision(
        True, "ok", qty=qty, capital=round(qty * entry_high, 2), max_loss=round(risk_amount + fees, 2),
        fees_round_trip=round(fees, 2), expected_net=round(expected, 2),
    )
