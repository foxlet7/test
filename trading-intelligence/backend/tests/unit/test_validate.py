from datetime import UTC, date, datetime
from decimal import Decimal as D

from app.marketdata.collector import history_range
from app.marketdata.types import Bar, CorporateAction
from app.marketdata.validate import missing_sessions, validate_bars


def bar(day, o, h, l, c, v=1000):
    return Bar(day, datetime(day.year, day.month, day.day, 21, tzinfo=UTC), D(o), D(h), D(l), D(c), D(v))


def test_inconsistent_ohlc_dropped():
    bars, issues = validate_bars("XNAS", [bar(date(2026, 11, 23), "10", "9", "8", "9.5")])
    assert bars == [] and issues[0].check == "OHLC_INCONSISTENT"


def test_saudi_move_beyond_price_limit_is_suspect():
    b = [bar(date(2026, 11, 23), "10", "10", "10", "10"), bar(date(2026, 11, 24), "12", "12", "12", "12")]
    out, issues = validate_bars("XSAU", b)
    assert out[1].quality == "SUSPECT" and "JUMP" in out[1].notes
    assert [i.check for i in issues] == ["JUMP"]


def test_us_large_move_allowed_under_threshold():
    b = [bar(date(2026, 11, 23), "10", "10", "10", "10"), bar(date(2026, 11, 24), "13", "13", "13", "13")]
    out, issues = validate_bars("XNAS", b)
    assert out[1].quality == "UNVERIFIED" and issues == []


def test_split_day_jump_not_flagged():
    b = [bar(date(2026, 11, 23), "100", "100", "100", "100"), bar(date(2026, 11, 24), "10", "10", "10", "10")]
    out, issues = validate_bars("XNAS", b, [CorporateAction("SPLIT", date(2026, 11, 24), ratio=D(10))])
    assert issues == []


def test_prev_close_from_database_is_used():
    out, issues = validate_bars("XSAU", [bar(date(2026, 11, 24), "20", "20", "20", "20")], prev_close=D("10"))
    assert out[0].quality == "SUSPECT"


def test_duplicates_and_zero_volume():
    d = date(2026, 11, 23)
    out, issues = validate_bars("XNAS", [bar(d, "1", "1", "1", "1", 0), bar(d, "1", "1", "1", "1")])
    assert len(out) == 1 and out[0].quality == "SUSPECT"
    assert {i.check for i in issues} == {"ZERO_VOLUME", "DUPLICATE"}


def test_missing_sessions_respects_holidays():
    have = {date(2026, 11, 23), date(2026, 11, 24), date(2026, 11, 27)}
    # 26 Nov is Thanksgiving (closed), so only the 25th is missing.
    assert missing_sessions("XNYS", have, date(2026, 11, 23), date(2026, 11, 27)) == [date(2026, 11, 25)]


def test_history_range():
    today = date(2026, 11, 29)
    assert history_range(None, today) == "10y"
    assert history_range(date(2026, 11, 20), today) == "1mo"
    assert history_range(date(2026, 7, 1), today) == "6mo"
    assert history_range(date(2025, 6, 1), today) == "2y"


def test_bars_older_than_saudi_calendar_are_kept_but_labelled():
    from app.marketdata import calendars
    from app.marketdata.yahoo import parse_daily

    t = int(datetime(2018, 5, 6, 7, 0, tzinfo=UTC).timestamp())  # a Sunday in 2018
    res = {
        "meta": {"currency": "SAR", "exchangeTimezoneName": "Asia/Riyadh"},
        "timestamp": [t],
        "indicators": {"quote": [{"open": [30.0], "high": [31.0], "low": [29.5], "close": [30.5], "volume": [100]}]},
    }
    h = parse_daily("XSAU", "2222", res, datetime(2026, 11, 29, tzinfo=UTC))
    assert calendars.first_day("XSAU") > date(2018, 5, 6)
    assert h.bars[0].notes == ("PRE_CALENDAR",) and h.bars[0].quality == "UNVERIFIED"
    assert h.bars[0].ts.astimezone(calendars.RIYADH).hour == 15
