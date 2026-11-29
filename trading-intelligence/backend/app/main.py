from contextlib import asynccontextmanager
from datetime import UTC, datetime

import redis
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import text

from app.core.config import get_settings
from app.core.modes import ModeTransitionError, parse_mode
from app.db import get_engine
from app.marketdata import calendars
from app.marketdata.universe import MARKET_CALENDAR_MIC, MARKETS
from app.system import ensure_state, get_mode, set_mode

VERSION = "0.1.0"


@asynccontextmanager
async def lifespan(_: FastAPI):
    with get_engine().begin() as conn:
        ensure_state(conn, get_settings().initial_mode)
    yield


app = FastAPI(title="AI Trading Intelligence", version=VERSION, lifespan=lifespan)


@app.get("/", include_in_schema=False)
def root() -> RedirectResponse:
    return RedirectResponse("/docs")


@app.get("/health")
def health() -> JSONResponse:
    checks: dict[str, object] = {}
    ok = True
    try:
        with get_engine().connect() as conn:
            checks["database"] = "ok"
            checks["timescaledb"] = conn.execute(
                text("SELECT extversion FROM pg_extension WHERE extname = 'timescaledb'")
            ).scalar_one()
            checks["mode"] = get_mode(conn).value
    except Exception as exc:  # health must report, never raise
        ok = False
        checks["database"] = f"error: {type(exc).__name__}"
    try:
        redis.Redis.from_url(get_settings().redis_url, socket_timeout=2).ping()
        checks["redis"] = "ok"
    except Exception as exc:
        ok = False
        checks["redis"] = f"error: {type(exc).__name__}"
    return JSONResponse(
        status_code=200 if ok else 503,
        content={"status": "ok" if ok else "degraded", "version": VERSION, "checks": checks},
    )


class ModeChange(BaseModel):
    mode: str
    reason: str = Field(min_length=3, max_length=500)


@app.get("/api/system/mode")
def read_mode() -> dict[str, str]:
    with get_engine().connect() as conn:
        return {"mode": get_mode(conn).value}


@app.post("/api/system/mode")
def change_mode(body: ModeChange) -> dict[str, str]:
    try:
        target = parse_mode(body.mode)
        with get_engine().begin() as conn:
            new = set_mode(conn, target, actor="investor", reason=body.reason)
    except ModeTransitionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"mode": new.value}


# ---------------- market data (Milestone 3) ----------------


@app.get("/api/markets/status")
def markets_status() -> list[dict]:
    """Open/closed state of each market, times in Riyadh time."""
    now = datetime.now(UTC)
    return [{"group": g, **calendars.status(MARKET_CALENDAR_MIC[g], now)} for g in MARKETS]


@app.get("/api/securities")
def list_securities(market: str | None = None) -> list[dict]:
    mics = list(MARKETS[market.upper()]) if market else [m for ms in MARKETS.values() for m in ms]
    with get_engine().connect() as conn:
        rows = conn.execute(
            text(
                """
                SELECT s.exchange_mic AS mic, s.symbol, s.name_en AS name, s.currency, s.instrument_type AS type,
                       s.is_benchmark AS benchmark, s.active,
                       (SELECT count(*) FROM candles c WHERE c.security_id = s.id AND c.interval = '1d') AS daily_bars,
                       (SELECT max(c.ts) FROM candles c WHERE c.security_id = s.id AND c.interval = '1d') AS last_bar_close
                FROM securities s WHERE s.exchange_mic = ANY(:mics) ORDER BY s.exchange_mic, s.symbol
                """
            ),
            {"mics": mics},
        ).mappings()
        return [dict(r) for r in rows]


@app.get("/api/securities/{mic}/{symbol}/daily")
def daily_bars(mic: str, symbol: str, limit: int = 100) -> dict:
    limit = max(1, min(limit, 5000))
    with get_engine().connect() as conn:
        rows = conn.execute(
            text(
                """
                SELECT (c.ts AT TIME ZONE e.tz)::date AS session, c.open, c.high, c.low, c.close, c.volume,
                       c.quality, c.source, c.received_ts
                FROM candles c JOIN securities s ON s.id = c.security_id JOIN exchanges e ON e.mic = s.exchange_mic
                WHERE s.exchange_mic = :mic AND s.symbol = :sym AND c.interval = '1d'
                ORDER BY c.ts DESC LIMIT :n
                """
            ),
            {"mic": mic.upper(), "sym": symbol.upper(), "n": limit},
        ).mappings()
        bars = [dict(r) for r in rows]
    if not bars:
        raise HTTPException(status_code=404, detail="no data for this symbol yet")
    return {"mic": mic.upper(), "symbol": symbol.upper(), "bars": bars[::-1]}


@app.get("/api/data/health")
def data_health() -> dict:
    """Is the free data flowing? Collector heartbeat, provider status, recent quality issues."""
    out: dict = {}
    try:
        hb = redis.Redis.from_url(get_settings().redis_url, socket_timeout=2).get("heartbeat:collector")
        age = (datetime.now(UTC) - datetime.fromisoformat(hb.decode())).total_seconds() if hb else None
        out["collector"] = {"last_heartbeat_seconds_ago": age, "alive": age is not None and age < 180}
    except Exception as exc:
        out["collector"] = {"alive": False, "error": type(exc).__name__}
    with get_engine().connect() as conn:
        out["providers"] = [
            dict(r)
            for r in conn.execute(
                text(
                    """
                    SELECT DISTINCT ON (p.name) p.name, h.status, h.ts, h.latency_ms, h.error_code
                    FROM provider_health h JOIN providers p ON p.id = h.provider_id
                    ORDER BY p.name, h.ts DESC
                    """
                )
            ).mappings()
        ]
        out["quality_issues_last_24h"] = [
            dict(r)
            for r in conn.execute(
                text(
                    """
                    SELECT check_name, severity, count(*) AS n FROM data_quality_events
                    WHERE ts > now() - interval '24 hours' GROUP BY 1, 2 ORDER BY n DESC
                    """
                )
            ).mappings()
        ]
    return out
