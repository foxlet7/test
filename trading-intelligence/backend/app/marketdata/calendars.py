"""Trading calendars for the US (XNYS) and Saudi (XSAU) markets.

Backed by the `exchange_calendars` library. Its XSAU calendar was checked against the Saudi
Exchange's 2026 announcements (Eid al-Fitr closure 17–23 Mar, National Day 23 Sep). Islamic
holidays follow moon sighting and can be announced at short notice. Overrides from official
announcements go in EXTRA_CLOSURES.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

import exchange_calendars as xc
import pandas as pd

RIYADH = ZoneInfo("Asia/Riyadh")

# Market code -> exchange_calendars calendar name. NASDAQ follows the NYSE calendar.
CALENDAR_FOR_MIC = {"XNYS": "XNYS", "XNAS": "XNYS", "ARCX": "XNYS", "XSAU": "XSAU"}

# Earliest date each calendar can evaluate. The library's XSAU holiday data starts in 2021, so
# older Saudi bars cannot be checked against trading days (they are labelled PRE_CALENDAR).
CALENDAR_START = {"XNYS": "2005-01-01", "XSAU": "2021-01-01"}

# Regular close in local time, used only for bars older than the calendar.
REGULAR_CLOSE_LOCAL = {"XNYS": (16, 0), "XSAU": (15, 0)}

# Closures announced by the exchange that the library may not know yet: {cal_name: {date, ...}}
EXTRA_CLOSURES: dict[str, set[date]] = {"XNYS": set(), "XSAU": set()}


@lru_cache
def _cal(name: str) -> xc.ExchangeCalendar:
    today = datetime.now(UTC).date()
    return xc.get_calendar(name, start=CALENDAR_START[name], end=str(today.replace(year=today.year + 1)))


def calendar_for(mic: str) -> xc.ExchangeCalendar:
    return _cal(CALENDAR_FOR_MIC[mic])


@dataclass(frozen=True)
class Session:
    day: date
    open: datetime  # UTC
    close: datetime  # UTC


def first_day(mic: str) -> date:
    return calendar_for(mic).first_session.date()


def regular_close_utc(mic: str, day: date) -> datetime:
    name = CALENDAR_FOR_MIC[mic]
    h, m = REGULAR_CLOSE_LOCAL[name]
    return datetime.combine(day, datetime.min.time(), ZoneInfo(calendar_for(mic).tz.key)).replace(hour=h, minute=m).astimezone(UTC)


def sessions_between(mic: str, start: date, end: date) -> list[Session]:
    name = CALENDAR_FOR_MIC[mic]
    cal = _cal(name)
    start = max(start, cal.first_session.date())
    end = min(end, cal.last_session.date())
    if start > end:
        return []
    out = []
    for s in cal.sessions_in_range(pd.Timestamp(start), pd.Timestamp(end)):
        d = s.date()
        if d in EXTRA_CLOSURES[name]:
            continue
        out.append(
            Session(
                d,
                cal.session_open(s).to_pydatetime(),
                cal.session_close(s).to_pydatetime(),
            )
        )
    return out


def session_on(mic: str, day: date) -> Session | None:
    found = sessions_between(mic, day, day)
    return found[0] if found else None


def is_open(mic: str, now: datetime) -> bool:
    s = session_on(mic, now.astimezone(ZoneInfo(calendar_for(mic).tz.key)).date())
    return bool(s and s.open <= now < s.close)


def last_completed_session(mic: str, now: datetime, settle: timedelta = timedelta(minutes=30)) -> Session | None:
    """The latest session whose close (plus a settling buffer) is in the past."""
    for s in reversed(sessions_between(mic, (now - timedelta(days=15)).date(), now.date())):
        if s.close + settle <= now:
            return s
    return None


def next_session(mic: str, now: datetime) -> Session | None:
    for s in sessions_between(mic, now.date(), (now + timedelta(days=20)).date()):
        if s.close > now:
            return s
    return None


def status(mic: str, now: datetime) -> dict:
    """Human-readable market status with times shown in Riyadh time."""
    nxt = next_session(mic, now)
    state = "OPEN" if is_open(mic, now) else "CLOSED"
    fmt = "%a %d %b %H:%M"
    return {
        "market": mic,
        "state": state,
        "next_open_riyadh": nxt.open.astimezone(RIYADH).strftime(fmt) if nxt and state == "CLOSED" else None,
        "closes_riyadh": nxt.close.astimezone(RIYADH).strftime(fmt) if nxt and state == "OPEN" else None,
    }
