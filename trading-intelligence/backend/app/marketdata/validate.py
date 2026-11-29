"""Data-quality checks for daily bars. Pure functions, no I/O."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal

from app.marketdata import calendars
from app.marketdata.types import Bar, CorporateAction

# A one-day close-to-close move above this is flagged SUSPECT (bad tick or unadjusted split).
# Tadawul limits daily moves to ±10%, so anything beyond about 10.5% there is wrong data.
MAX_DAILY_MOVE = {"XSAU": Decimal("0.105"), "XNYS": Decimal("0.5"), "XNAS": Decimal("0.5"), "ARCX": Decimal("0.5")}

QUALITY_RANK = {"OK": 0, "UNVERIFIED": 1, "SUSPECT": 2, "INVALID": 3}


@dataclass(frozen=True)
class Issue:
    check: str
    severity: str  # WARN | ERROR
    session: date | None
    detail: str


def _worse(a: str, b: str) -> str:
    return a if QUALITY_RANK[a] >= QUALITY_RANK[b] else b


def validate_bars(
    mic: str,
    bars: list[Bar],
    actions: list[CorporateAction] = (),
    prev_close: Decimal | None = None,
) -> tuple[list[Bar], list[Issue]]:
    """Returns (bars that may be stored, issues). INVALID bars are dropped, SUSPECT ones flagged."""
    issues: list[Issue] = []
    split_days = {a.ex_date for a in actions if a.type == "SPLIT"}
    seen: set[date] = set()
    out: list[Bar] = []
    limit = MAX_DAILY_MOVE[mic]

    for b in sorted(bars, key=lambda x: x.session):
        if b.session in seen:
            issues.append(Issue("DUPLICATE", "WARN", b.session, "duplicate bar ignored"))
            continue
        seen.add(b.session)

        if min(b.open, b.high, b.low, b.close) <= 0 or b.high < max(b.open, b.close, b.low) or b.low > min(b.open, b.close):
            issues.append(Issue("OHLC_INCONSISTENT", "ERROR", b.session, f"o={b.open} h={b.high} l={b.low} c={b.close}"))
            continue

        quality, notes = b.quality, list(b.notes)
        if "NOT_A_SESSION" in notes:
            issues.append(Issue("NOT_A_SESSION", "WARN", b.session, "bar on a non-trading day"))
        if b.volume is not None and b.volume < 0:
            issues.append(Issue("NEGATIVE_VOLUME", "ERROR", b.session, str(b.volume)))
            continue
        if b.volume == 0:
            quality = _worse(quality, "SUSPECT")
            notes.append("ZERO_VOLUME")
            issues.append(Issue("ZERO_VOLUME", "WARN", b.session, "no volume on a session"))
        if prev_close and b.session not in split_days:
            move = abs(b.close / prev_close - 1)
            if move > limit:
                quality = _worse(quality, "SUSPECT")
                notes.append("JUMP")
                issues.append(Issue("JUMP", "WARN", b.session, f"close moved {move:.1%} vs previous close"))
        prev_close = b.close
        out.append(replace(b, quality=quality, notes=tuple(notes)))

    return out, issues


def missing_sessions(mic: str, have: set[date], start: date, end: date) -> list[date]:
    """Trading sessions in [start, end] for which no bar exists."""
    return [s.day for s in calendars.sessions_between(mic, start, end) if s.day not in have]
