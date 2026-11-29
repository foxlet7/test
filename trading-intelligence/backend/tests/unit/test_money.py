from decimal import Decimal

import pytest

from app.core.money import USD_SAR_PEG, CurrencyMismatchError, Money


def test_addition_same_currency():
    assert Money.of("10.10", "SAR") + Money.of("0.20", "SAR") == Money.of("10.30", "SAR")


def test_mixed_currencies_refused():
    with pytest.raises(CurrencyMismatchError):
        Money.of(1, "SAR") + Money.of(1, "USD")


def test_float_refused():
    with pytest.raises(TypeError):
        Money(0.1, "SAR")
    with pytest.raises(TypeError):
        Money.of(1, "SAR") * 1.5


def test_unknown_currency_refused():
    with pytest.raises(ValueError):
        Money.of(1, "EUR")


def test_conversion_with_peg():
    assert Money.of(100, "USD").convert("SAR", USD_SAR_PEG) == Money.of("375", "SAR")


def test_conversion_rejects_bad_rate():
    with pytest.raises(ValueError):
        Money.of(1, "USD").convert("SAR", Decimal("0"))


def test_no_binary_float_drift():
    total = Money.of(0, "SAR")
    for _ in range(10):
        total = total + Money.of("0.1", "SAR")
    assert total == Money.of(1, "SAR")
