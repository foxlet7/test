from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.modes import Mode


def test_defaults_are_safe(monkeypatch):
    monkeypatch.delenv("INITIAL_MODE", raising=False)
    s = Settings(_env_file=None)
    assert s.initial_mode is Mode.PAPER
    assert s.starting_equity_sar == Decimal("5000")
    assert s.primary_market == "US"


def test_invalid_mode_rejected():
    with pytest.raises((ValidationError, ValueError)):
        Settings(_env_file=None, initial_mode="LIVE_AUTO")


def test_invalid_market_rejected():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, primary_market="UK")
