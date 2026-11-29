from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal


@dataclass(frozen=True)
class Bar:
    """One completed daily bar. `ts` is the session close (UTC): the bar exists only from then on."""

    session: date
    ts: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal | None
    quality: str = "UNVERIFIED"
    notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class Quote:
    last: Decimal
    ts: datetime  # provider's market time for `last`
    received_ts: datetime
    currency: str
    is_delayed: bool

    @property
    def freshness_ms(self) -> int:
        return int((self.received_ts - self.ts).total_seconds() * 1000)


@dataclass(frozen=True)
class CorporateAction:
    type: str  # DIVIDEND | SPLIT
    ex_date: date
    amount: Decimal | None = None
    ratio: Decimal | None = None


@dataclass
class DailyHistory:
    symbol: str
    currency: str
    bars: list[Bar] = field(default_factory=list)
    actions: list[CorporateAction] = field(default_factory=list)
    skipped_partial: int = 0  # today's unfinished bar(s), never stored
    skipped_null: int = 0  # rows the provider returned without prices
