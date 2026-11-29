"""Money with an explicit currency. Uses Decimal, never float."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal

SUPPORTED_CURRENCIES = frozenset({"SAR", "USD"})
QUANT = Decimal("0.000001")


class CurrencyMismatchError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Money:
    amount: Decimal
    currency: str

    def __post_init__(self) -> None:
        if self.currency not in SUPPORTED_CURRENCIES:
            raise ValueError(f"Unsupported currency {self.currency!r}")
        if isinstance(self.amount, float):
            raise TypeError("Use Decimal or str for money, never float")
        object.__setattr__(self, "amount", Decimal(self.amount).quantize(QUANT, ROUND_HALF_EVEN))

    @classmethod
    def of(cls, amount: str | int | Decimal, currency: str) -> Money:
        return cls(Decimal(str(amount)), currency)

    def _same(self, other: Money) -> None:
        if self.currency != other.currency:
            raise CurrencyMismatchError(f"{self.currency} vs {other.currency}")

    def __add__(self, other: Money) -> Money:
        self._same(other)
        return Money(self.amount + other.amount, self.currency)

    def __sub__(self, other: Money) -> Money:
        self._same(other)
        return Money(self.amount - other.amount, self.currency)

    def __mul__(self, factor: Decimal | int) -> Money:
        if isinstance(factor, float):
            raise TypeError("Multiply money by Decimal or int, never float")
        return Money(self.amount * Decimal(factor), self.currency)

    def __neg__(self) -> Money:
        return Money(-self.amount, self.currency)

    def __lt__(self, other: Money) -> bool:
        self._same(other)
        return self.amount < other.amount

    def __le__(self, other: Money) -> bool:
        self._same(other)
        return self.amount <= other.amount

    def convert(self, to_currency: str, rate: Decimal) -> Money:
        """Convert using `rate` = units of `to_currency` per 1 unit of self.currency."""
        if isinstance(rate, float) or rate <= 0:
            raise ValueError("rate must be a positive Decimal")
        if to_currency == self.currency:
            return self
        return Money(self.amount * rate, to_currency)

    def __str__(self) -> str:
        return f"{self.amount.quantize(Decimal('0.01'))} {self.currency}"


# The SAR is pegged at 3.75 per USD. Actual broker conversions are recorded as ledger
# events with their own rate and fee. This constant is only a fallback for estimates.
USD_SAR_PEG = Decimal("3.75")
