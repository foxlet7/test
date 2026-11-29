"""Collection jobs: verify the universe, keep daily history complete, poll quotes in session."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import Engine

from app.marketdata import calendars, store
from app.marketdata.universe import EXCHANGE_NAME_TO_MIC, MARKET_CALENDAR_MIC, MARKETS, seed_entries
from app.marketdata.validate import Issue, missing_sessions, validate_bars
from app.marketdata.yahoo import SOURCE, ProviderError, YahooClient

log = logging.getLogger("collector")


@dataclass
class JobResult:
    ok: int = 0
    failed: int = 0
    bars_written: int = 0
    issues: int = 0
    errors: list[str] = field(default_factory=list)

    @property
    def status(self) -> str:
        if self.failed == 0:
            return "UP"
        return "DOWN" if self.ok == 0 else "DEGRADED"


def history_range(last: date | None, today: date) -> str:
    if last is None:
        return "10y"
    days = (today - last).days
    for limit, rng in ((25, "1mo"), (170, "6mo"), (700, "2y")):
        if days < limit:
            return rng
    return "10y"


class Collector:
    def __init__(
        self,
        engine: Engine,
        client: YahooClient,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        heartbeat: Callable[[], None] = lambda: None,
    ):
        self.engine = engine
        self.client = client
        self.now = now
        self.heartbeat = heartbeat  # called after every symbol, so long jobs still show "alive"

    @staticmethod
    def _fail(res: JobResult, symbol: str, exc: Exception) -> None:
        """One bad symbol must never stop the others."""
        res.failed += 1
        msg = str(exc) if isinstance(exc, ProviderError) else f"{symbol}: {type(exc).__name__}: {exc}"
        res.errors.append(msg[:300])
        if not isinstance(exc, ProviderError):
            log.exception("unexpected error for %s", symbol)

    def _finish(self, job: str, res: JobResult, started: float) -> JobResult:
        with self.engine.begin() as conn:
            store.record_health(
                conn, SOURCE, res.status, int((time.monotonic() - started) * 1000), "; ".join(res.errors[:3]) or None
            )
        log.info("%s: %s ok=%d failed=%d bars=%d issues=%d", job, res.status, res.ok, res.failed, res.bars_written, res.issues)
        return res

    # ---- universe ----
    def seed_universe(self) -> JobResult:
        started, res = time.monotonic(), JobResult()
        with self.engine.connect() as conn:
            done = store.verified_symbols(conn)
        for e in seed_entries():
            if e["symbol"] in done:
                continue
            self.heartbeat()
            probe_mic = MARKETS[e["market"]][0]
            try:
                meta = self.client.meta(probe_mic, e["symbol"])
            except Exception as exc:
                self._fail(res, e["symbol"], exc)
                continue
            mic = EXCHANGE_NAME_TO_MIC.get(meta.get("fullExchangeName", ""))
            expected_currency = "SAR" if e["market"] == "SA" else "USD"
            if mic not in MARKETS[e["market"]] or meta.get("currency") != expected_currency:
                res.failed += 1
                res.errors.append(f"{e['symbol']}: unexpected listing {meta.get('fullExchangeName')}/{meta.get('currency')}")
                continue
            with self.engine.begin() as conn:
                store.upsert_security(conn, mic, e["symbol"], meta.get("longName") or meta.get("shortName"),
                                      meta["currency"], e["type"], e["benchmark"])
            res.ok += 1
        return self._finish("seed_universe", res, started)

    # ---- daily history ----
    def update_daily(self, market: str) -> JobResult:
        started, res = time.monotonic(), JobResult()
        now = self.now()
        cal_mic = MARKET_CALENDAR_MIC[market]
        target = calendars.last_completed_session(cal_mic, now)
        if target is None:
            return self._finish(f"daily[{market}]", res, started)
        with self.engine.connect() as conn:
            secs = store.active_securities(conn, MARKETS[market])
        for sec in secs:
            self.heartbeat()
            try:
                self._update_one(sec, target.day, now, res)
                res.ok += 1
            except Exception as exc:
                self._fail(res, sec["symbol"], exc)
        return self._finish(f"daily[{market}]", res, started)

    def _update_one(self, sec: dict, target_day: date, now: datetime, res: JobResult) -> None:
        with self.engine.connect() as conn:
            last = store.last_daily(conn, sec["id"], SOURCE)
        if last and last[0] >= target_day:
            return  # already complete
        hist = self.client.daily(sec["mic"], sec["symbol"], history_range(last[0] if last else None, now.date()), now)
        if not hist.bars:
            raise ProviderError(f"{sec['symbol']}: no completed bars returned")
        with self.engine.begin() as conn:
            prev = store.close_before(conn, sec["id"], SOURCE, hist.bars[0].session)
            bars, issues = validate_bars(sec["mic"], hist.bars, hist.actions, prev)
            res.bars_written += store.upsert_bars(conn, sec["id"], bars, SOURCE)
            store.upsert_actions(conn, sec["id"], hist.actions, hist.currency, SOURCE)
            # Gap check over the period just fetched (Yahoo occasionally omits days).
            start = bars[0].session if bars else target_day
            have = store.stored_sessions(conn, sec["id"], SOURCE, start, target_day)
            gaps = missing_sessions(sec["mic"], have, start, target_day)
            if gaps:
                shown = ", ".join(str(d) for d in gaps[:10])
                issues.append(Issue("MISSING_BARS", "WARN", gaps[-1], f"{len(gaps)} missing session(s): {shown}"))
            store.record_issues(conn, sec["id"], issues, SOURCE)
            res.issues += len(issues)

    def backfill_new(self) -> JobResult | None:
        """Download history for securities that have none yet (e.g. a stock the investor just bought)."""
        with self.engine.connect() as conn:
            secs = store.securities_without_history(conn)
        if not secs:
            return None
        started, res = time.monotonic(), JobResult()
        now = self.now()
        for sec in secs:
            self.heartbeat()
            target = calendars.last_completed_session(sec["mic"], now)
            if target is None:
                continue
            try:
                self._update_one(sec, target.day, now, res)
                res.ok += 1
            except Exception as exc:
                self._fail(res, sec["symbol"], exc)
        return self._finish("backfill_new", res, started)

    # ---- quotes ----
    def poll_quotes(self, market: str) -> JobResult:
        started, res = time.monotonic(), JobResult()
        if not calendars.is_open(MARKET_CALENDAR_MIC[market], self.now()):
            return res
        with self.engine.connect() as conn:
            secs = store.active_securities(conn, MARKETS[market])
        for sec in secs:
            self.heartbeat()
            try:
                q = self.client.quote(sec["mic"], sec["symbol"], self.now())
            except Exception as exc:
                self._fail(res, sec["symbol"], exc)
                continue
            with self.engine.begin() as conn:
                store.insert_quote(conn, sec["id"], q, SOURCE)
                if q.freshness_ms > 30 * 60 * 1000:
                    store.record_issues(
                        conn, sec["id"],
                        [Issue("STALE_QUOTE", "WARN", None, f"quote is {q.freshness_ms // 60000} min old during session")],
                        SOURCE,
                    )
                    res.issues += 1
            res.ok += 1
        return self._finish(f"quotes[{market}]", res, started)


def due_for_daily(market: str, last_done: dict, now: datetime) -> bool:
    """True when a new session has completed since the last successful daily run for `market`."""
    s = calendars.last_completed_session(MARKET_CALENDAR_MIC[market], now)
    return s is not None and last_done.get(market) != s.day


QUOTE_INTERVAL = timedelta(minutes=5)
