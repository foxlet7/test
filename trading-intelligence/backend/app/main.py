from contextlib import asynccontextmanager

import redis
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import text

from app.core.config import get_settings
from app.core.modes import ModeTransitionError, parse_mode
from app.db import get_engine
from app.system import ensure_state, get_mode, set_mode

VERSION = "0.1.0"


@asynccontextmanager
async def lifespan(_: FastAPI):
    with get_engine().begin() as conn:
        ensure_state(conn, get_settings().initial_mode)
    yield


app = FastAPI(title="AI Trading Intelligence", version=VERSION, lifespan=lifespan)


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
