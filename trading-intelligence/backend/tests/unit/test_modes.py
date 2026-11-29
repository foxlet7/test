import pytest

from app.core.modes import (
    LIVE_RECOMMENDATION_MODES,
    Mode,
    ModeTransitionError,
    check_transition,
    parse_mode,
)


def test_there_is_no_automatic_execution_mode():
    names = {m.value for m in Mode}
    assert names == {"DEVELOPMENT", "BACKTEST", "PAPER", "ADVISORY"}
    assert not any("AUTO" in n or "LIVE" in n for n in names)


@pytest.mark.parametrize("bad", ["LIVE", "LIVE_AUTO", "AUTO", "real", ""])
def test_unknown_modes_are_rejected(bad):
    with pytest.raises(ModeTransitionError):
        parse_mode(bad)


def test_parse_is_case_insensitive():
    assert parse_mode(" paper ") is Mode.PAPER


def test_advisory_only_reachable_from_paper():
    check_transition(Mode.PAPER, Mode.ADVISORY)
    for start in (Mode.DEVELOPMENT, Mode.BACKTEST):
        with pytest.raises(ModeTransitionError):
            check_transition(start, Mode.ADVISORY)


def test_same_mode_is_noop():
    check_transition(Mode.ADVISORY, Mode.ADVISORY)


def test_only_advisory_sends_live_recommendations():
    assert LIVE_RECOMMENDATION_MODES == {Mode.ADVISORY}
