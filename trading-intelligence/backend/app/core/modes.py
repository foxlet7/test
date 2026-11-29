"""Operating modes.

There is deliberately no mode that submits real orders. The investor always executes manually.
Adding such a mode needs a new written approval and a change to docs/SECURITY.md.
"""

from enum import StrEnum


class Mode(StrEnum):
    DEVELOPMENT = "DEVELOPMENT"  # testing features and integrations
    BACKTEST = "BACKTEST"  # historical strategy testing only
    PAPER = "PAPER"  # live analysis, simulated transactions
    ADVISORY = "ADVISORY"  # live recommendations, investor executes manually


# Mode changes that are allowed. ADVISORY is reachable only from PAPER, so live
# recommendations always follow a paper-trading period.
ALLOWED_TRANSITIONS: dict[Mode, frozenset[Mode]] = {
    Mode.DEVELOPMENT: frozenset({Mode.BACKTEST, Mode.PAPER}),
    Mode.BACKTEST: frozenset({Mode.DEVELOPMENT, Mode.PAPER}),
    Mode.PAPER: frozenset({Mode.DEVELOPMENT, Mode.BACKTEST, Mode.ADVISORY}),
    Mode.ADVISORY: frozenset({Mode.PAPER, Mode.DEVELOPMENT}),
}

# Modes in which real-money BUY/SELL recommendations may be sent to the investor.
LIVE_RECOMMENDATION_MODES = frozenset({Mode.ADVISORY})


class ModeTransitionError(ValueError):
    pass


def parse_mode(value: str) -> Mode:
    try:
        return Mode(value.strip().upper())
    except ValueError as exc:
        allowed = ", ".join(m.value for m in Mode)
        raise ModeTransitionError(f"Unknown mode {value!r}. Allowed: {allowed}") from exc


def check_transition(current: Mode, target: Mode) -> None:
    if current == target:
        return
    if target not in ALLOWED_TRANSITIONS[current]:
        raise ModeTransitionError(f"Transition {current} -> {target} is not allowed")
