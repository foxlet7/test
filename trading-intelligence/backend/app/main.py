from contextlib import asynccontextmanager
from datetime import UTC, datetime

import redis
from fastapi import FastAPI, HTTPException
from pathlib import Path

from fastapi.responses import FileResponse, JSONResponse, Response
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
def home() -> FileResponse:
    """Simple status page for the investor (the technical page stays at /docs)."""
    return FileResponse(Path(__file__).parent / "static" / "index.html")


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


@app.get("/api/overview")
def overview() -> dict:
    """Everything the status page shows, in one call."""
    with get_engine().connect() as conn:
        mode = get_mode(conn).value
        rows = conn.execute(
            text(
                """
                WITH last2 AS (
                  SELECT c.security_id, c.ts, c.close,
                         row_number() OVER (PARTITION BY c.security_id ORDER BY c.ts DESC) AS rn
                  FROM candles c
                  WHERE c.interval = '1d' AND c.quality <> 'SUSPECT' AND c.ts > now() - interval '30 days'
                )
                SELECT s.exchange_mic AS mic, s.symbol, s.name_en AS name, s.currency, s.is_benchmark AS benchmark,
                       (SELECT count(*) FROM candles c WHERE c.security_id = s.id AND c.interval = '1d') AS daily_bars,
                       l1.close AS last_close, (l1.ts AT TIME ZONE e.tz)::date AS last_session, l2.close AS prev_close,
                       q.last AS live_price, q.ts AS live_ts
                FROM securities s
                JOIN exchanges e ON e.mic = s.exchange_mic
                LEFT JOIN last2 l1 ON l1.security_id = s.id AND l1.rn = 1
                LEFT JOIN last2 l2 ON l2.security_id = s.id AND l2.rn = 2
                LEFT JOIN LATERAL (
                  SELECT last, ts FROM quotes WHERE security_id = s.id AND ts > now() - interval '1 day'
                  ORDER BY ts DESC LIMIT 1
                ) q ON true
                WHERE s.active
                ORDER BY s.is_benchmark DESC, s.exchange_mic = 'XSAU', s.symbol
                """
            )
        ).mappings()
        stocks = [dict(r) for r in rows]
    return {"mode": mode, "markets": markets_status(), "data": data_health(), "stocks": stocks}


# ---------------- Telegram ----------------


@app.get("/api/telegram")
def telegram_status() -> dict:
    """Setup state for the status page. Never returns the token."""
    configured = get_settings().telegram_bot_token is not None
    try:
        state = redis.Redis.from_url(get_settings().redis_url, socket_timeout=2).get("telegram:state")
        state = state.decode() if state else "STARTING"
    except Exception:
        state = "UNKNOWN"
    with get_engine().connect() as conn:
        link = conn.execute(text("SELECT bot_username, chat_id, linked_at, pairing_code FROM telegram_link WHERE id = 1")).mappings().one()
    connect_url = None
    if configured and not link["chat_id"] and link["bot_username"] and link["pairing_code"]:
        connect_url = f"https://t.me/{link['bot_username']}?start={link['pairing_code']}"
    return {
        "configured": configured,
        "state": state if configured else "NOT_CONFIGURED",
        "bot_username": link["bot_username"],
        "linked": link["chat_id"] is not None,
        "linked_at": link["linked_at"],
        "connect_url": connect_url,
    }


@app.post("/api/telegram/test")
def telegram_test() -> dict:
    from app.notify import queue

    with get_engine().begin() as conn:
        if conn.execute(text("SELECT chat_id FROM telegram_link WHERE id = 1")).scalar() is None:
            raise HTTPException(status_code=409, detail="Telegram is not connected yet")
        queue.enqueue(conn, f"test:{datetime.now(UTC).isoformat()}", "🔔 Test message: your alerts are working.")
    return {"queued": True}


@app.post("/api/telegram/disconnect")
def telegram_disconnect() -> dict:
    """Forget the linked chat (e.g. new phone). A new Connect link appears on the status page."""
    with get_engine().begin() as conn:
        conn.execute(text("UPDATE telegram_link SET chat_id = NULL, linked_at = NULL, pairing_code = NULL WHERE id = 1"))
        conn.execute(text("INSERT INTO audit_log (actor, action, entity) VALUES ('investor', 'TELEGRAM_UNLINKED', 'telegram_link')"))
    return {"disconnected": True}


@app.get("/api/telegram/qr.svg", include_in_schema=False)
def telegram_qr() -> Response:
    """QR code of the Connect link, to scan with the phone camera."""
    import io

    import segno

    url = telegram_status()["connect_url"]
    if not url:
        raise HTTPException(status_code=404, detail="no connect link right now")
    buf = io.BytesIO()
    segno.make(url, error="m").save(buf, kind="svg", scale=6, border=2, dark="#111", light="#fff")
    return Response(buf.getvalue(), media_type="image/svg+xml", headers={"Cache-Control": "no-store"})


# ---------------- the investor's holdings ----------------


@app.get("/api/positions")
def list_positions() -> dict:
    from decimal import Decimal

    from app.core.money import USD_SAR_PEG
    from app.portfolio import ledger, levels

    now = datetime.now(UTC)
    with get_engine().connect() as conn:
        pos = ledger.positions(conn)
        lv = levels.active_levels(conn)
        out, total_sar = [], Decimal(0)
        for p in pos:
            lp = levels.latest_price(conn, p.security_id, now)
            pnl = (p.qty * lp["price"] - p.cost_basis) if lp else None
            if pnl is not None:
                total_sar += pnl * (USD_SAR_PEG if p.currency == "USD" else 1)
            out.append({
                "symbol": p.symbol, "name": p.name, "currency": p.currency, "qty": p.qty,
                "avg_cost": round(p.avg_cost, 4), "price": lp["price"] if lp else None,
                "price_kind": lp["kind"] if lp else None, "prev_close": lp["prev_close"] if lp else None,
                "pnl": round(pnl, 2) if pnl is not None else None,
                "pnl_pct": round(pnl / p.cost_basis * 100, 2) if pnl is not None and p.cost_basis else None,
                "stop": lv.get(p.security_id, {}).get("STOP", {}).get("price"),
                "target": lv.get(p.security_id, {}).get("TARGET", {}).get("price"),
            })
    return {"positions": out, "total_pnl_sar": round(total_sar, 2)}
