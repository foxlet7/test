from datetime import UTC, date, datetime

from app.marketdata import calendars


def _days(mic, a, b):
    return [s.day for s in calendars.sessions_between(mic, a, b)]


def test_saudi_eid_al_fitr_2026_matches_exchange_announcement():
    # Saudi Exchange: trading stops after Mon 16 Mar 2026 and resumes Tue 24 Mar 2026.
    assert _days("XSAU", date(2026, 3, 15), date(2026, 3, 25)) == [
        date(2026, 3, 15), date(2026, 3, 16), date(2026, 3, 24), date(2026, 3, 25)
    ]


def test_saudi_national_day_2026_closed():
    assert date(2026, 9, 23) not in _days("XSAU", date(2026, 9, 20), date(2026, 9, 24))


def test_saudi_week_is_sunday_to_thursday():
    assert {d.weekday() for d in _days("XSAU", date(2026, 11, 1), date(2026, 11, 30))} == {6, 0, 1, 2, 3}


def test_saudi_hours_10_to_15_riyadh():
    s = calendars.session_on("XSAU", date(2026, 11, 29))
    assert s.open.astimezone(calendars.RIYADH).hour == 10
    assert s.close.astimezone(calendars.RIYADH).hour == 15


def test_us_thanksgiving_closed_and_early_close():
    assert date(2026, 11, 26) not in _days("XNYS", date(2026, 11, 23), date(2026, 11, 30))
    friday = calendars.session_on("XNAS", date(2026, 11, 27))
    assert friday.close == datetime(2026, 11, 27, 18, 0, tzinfo=UTC)  # 13:00 New York


def test_us_session_in_riyadh_time_winter():
    s = calendars.session_on("XNYS", date(2026, 12, 1))
    assert s.open.astimezone(calendars.RIYADH).strftime("%H:%M") == "17:30"
    assert s.close.astimezone(calendars.RIYADH).strftime("%H:%M") == "00:00"


def test_is_open_and_last_completed():
    during = datetime(2026, 11, 29, 9, 0, tzinfo=UTC)  # 12:00 Riyadh, Sunday
    assert calendars.is_open("XSAU", during)
    assert not calendars.is_open("XNYS", during)  # Sunday in New York
    # During the session, the latest completed Saudi session is the previous Thursday.
    assert calendars.last_completed_session("XSAU", during).day == date(2026, 11, 26)
    after = datetime(2026, 11, 29, 13, 0, tzinfo=UTC)
    assert calendars.last_completed_session("XSAU", after).day == date(2026, 11, 29)
