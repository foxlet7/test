"""Yahoo Finance public chart endpoint (free, unofficial).

Best effort only: there is no official API, no SLA, and the endpoint may change or be blocked.
Every record is tagged source='yahoo' and quality UNVERIFIED until reconciled against a second
source. See docs/FEASIBILITY_STUDY.md §8.
"""

from __future__ import annotations

import random
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import httpx

from app.marketdata import calendars
from app.marketdata.types import Bar, CorporateAction, DailyHistory, Quote

BASE = "https://query1.finance.yahoo.com/v8/finance/chart/"
HEADERS = {"User-Agent": "Mozilla/5.0 (personal research tool)"}
SOURCE = "yahoo"


class ProviderError(RuntimeError):
    pass


def yahoo_symbol(mic: str, symbol: str) -> str:
    if mic == "XSAU":
        return f"{symbol}.SR"
    return symbol.replace(".", "-")  # BRK.B -> BRK-B


def _dec(x: float | None, places: int = 4) -> Decimal | None:
    if x is None:
        return None
    return Decimal(str(round(float(x), places)))


class YahooClient:
    def __init__(
        self,
        client: httpx.Client | None = None,
        min_interval_s: float = 0.5,
        max_retries: int = 4,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self._client = client or httpx.Client(headers=HEADERS, timeout=20)
        self._min_interval = min_interval_s
        self._max_retries = max_retries
        self._sleep = sleep
        self._last_call = 0.0

    # ---- transport with rate limiting and backoff ----
    def _get(self, ysym: str, params: dict) -> dict:
        attempt = 0
        while True:
            wait = self._min_interval - (time.monotonic() - self._last_call)
            if wait > 0:
                self._sleep(wait)
            self._last_call = time.monotonic()
            try:
                r = self._client.get(BASE + ysym, params=params)
            except httpx.TransportError as exc:
                status, err = None, f"{type(exc).__name__}"
            else:
                if r.status_code == 200:
                    try:
                        body = r.json()
                    except ValueError as exc:  # e.g. an HTML consent or error page
                        raise ProviderError(f"{ysym}: response was not JSON") from exc
                    chart = body.get("chart") or {}
                    if chart.get("error"):
                        raise ProviderError(f"{ysym}: {chart['error']}")
                    if not chart.get("result"):
                        raise ProviderError(f"{ysym}: empty result")
                    return chart["result"][0]
                if r.status_code == 404:
                    raise ProviderError(f"{ysym}: not found (404)")
                status, err = r.status_code, f"HTTP {r.status_code}"
                if status not in (429, 500, 502, 503, 504):
                    raise ProviderError(f"{ysym}: {err}")
            attempt += 1
            if attempt > self._max_retries:
                raise ProviderError(f"{ysym}: {err} after {self._max_retries} retries")
            retry_after = None
            if status == 429 and r.headers.get("Retry-After", "").isdigit():
                retry_after = float(r.headers["Retry-After"])
            backoff = retry_after or min(60.0, (2**attempt) + random.uniform(0, 1))
            self._sleep(backoff)

    # ---- public API ----
    def meta(self, mic: str, symbol: str) -> dict:
        return self._get(yahoo_symbol(mic, symbol), {"range": "5d", "interval": "1d"})["meta"]

    def daily(self, mic: str, symbol: str, range_: str = "10y", now: datetime | None = None) -> DailyHistory:
        res = self._get(
            yahoo_symbol(mic, symbol),
            {"range": range_, "interval": "1d", "events": "div,split", "includeAdjustedClose": "true"},
        )
        return parse_daily(mic, symbol, res, now or datetime.now(UTC))

    def quote(self, mic: str, symbol: str, now: datetime | None = None) -> Quote:
        res = self._get(yahoo_symbol(mic, symbol), {"range": "1d", "interval": "5m"})
        return parse_quote(res, now or datetime.now(UTC))


def parse_daily(mic: str, symbol: str, res: dict, now: datetime) -> DailyHistory:
    meta = res["meta"]
    tz = ZoneInfo(meta.get("exchangeTimezoneName") or calendars.calendar_for(mic).tz.key)
    hist = DailyHistory(symbol=symbol, currency=meta.get("currency", ""))
    q = res["indicators"]["quote"][0]
    stamps = res.get("timestamp") or []
    if stamps:
        first = datetime.fromtimestamp(stamps[0], UTC).astimezone(tz).date()
        last = datetime.fromtimestamp(stamps[-1], UTC).astimezone(tz).date()
        sessions = {s.day: s for s in calendars.sessions_between(mic, first, last)}
    else:
        sessions = {}

    for i, t in enumerate(stamps):
        day = datetime.fromtimestamp(t, UTC).astimezone(tz).date()
        o, h, lo, c, v = (q[k][i] for k in ("open", "high", "low", "close", "volume"))
        if None in (o, h, lo, c):
            hist.skipped_null += 1
            continue
        sess = sessions.get(day)
        notes: list[str] = []
        quality = "UNVERIFIED"
        if sess is None and day < calendars.first_day(mic):
            # Older than the calendar data: cannot be checked against trading days.
            close_ts, notes = calendars.regular_close_utc(mic, day), ["PRE_CALENDAR"]
        elif sess is None:
            # Provider has a bar on a day our calendar says is closed.
            close_ts = datetime.combine(day, datetime.min.time(), tz).astimezone(UTC) + timedelta(hours=23)
            quality, notes = "SUSPECT", ["NOT_A_SESSION"]
        else:
            close_ts = sess.close
        # Never store an unfinished bar: the session must be closed (plus a settling buffer).
        if close_ts + timedelta(minutes=30) > now:
            hist.skipped_partial += 1
            continue
        hist.bars.append(
            Bar(day, close_ts, _dec(o), _dec(h), _dec(lo), _dec(c), _dec(v, 0), quality, tuple(notes))
        )

    events = res.get("events") or {}
    for e in (events.get("dividends") or {}).values():
        hist.actions.append(
            CorporateAction("DIVIDEND", datetime.fromtimestamp(e["date"], UTC).astimezone(tz).date(), amount=_dec(e["amount"], 6))
        )
    for e in (events.get("splits") or {}).values():
        ratio = Decimal(str(e["numerator"])) / Decimal(str(e["denominator"]))
        hist.actions.append(
            CorporateAction("SPLIT", datetime.fromtimestamp(e["date"], UTC).astimezone(tz).date(), ratio=ratio)
        )
    return hist


def parse_quote(res: dict, now: datetime) -> Quote:
    meta = res["meta"]
    price, t = meta.get("regularMarketPrice"), meta.get("regularMarketTime")
    if price is None or t is None:
        raise ProviderError("quote missing price or time")
    # Yahoo does not state whether a quote is real-time. Treat it as delayed, and rely on the
    # measured freshness (now - market time) instead.
    return Quote(_dec(price), datetime.fromtimestamp(t, UTC), now, meta.get("currency", ""), is_delayed=True)
