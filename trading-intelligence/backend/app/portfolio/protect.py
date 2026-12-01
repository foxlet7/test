"""Protective trailing stop for the investor's own holdings.

Same exit logic as the tested slow-trend rule (S2): highest close since the holding started,
minus 3 x ATR(14), and the stop never moves down. This is an exit aid, not a buy signal.
"""

from __future__ import annotations

from datetime import datetime

import pandas as pd
from sqlalchemy import Connection, text

from app.analytics.indicators import atr

ATR_MULT = 3.0


def suggested_stop(conn: Connection, security_id: int, since: datetime | None) -> float | None:
    rows = conn.execute(
        text(
            """SELECT (c.ts AT TIME ZONE e.tz)::date AS d, c.open::float8 AS open, c.high::float8 AS high,
                      c.low::float8 AS low, c.close::float8 AS close
               FROM candles c JOIN securities s ON s.id = c.security_id JOIN exchanges e ON e.mic = s.exchange_mic
               WHERE c.security_id = :s AND c.interval = '1d' AND c.quality <> 'SUSPECT'
               ORDER BY c.ts DESC LIMIT 400"""
        ),
        {"s": security_id},
    ).all()
    if len(rows) < 30:
        return None
    df = pd.DataFrame(rows, columns=["d", "open", "high", "low", "close"]).set_index("d").sort_index()
    df["atr14"] = atr(df, 14)
    start = since.date() if since else df.index[-1]
    seg = df[df.index >= start]
    if seg.empty:
        seg = df.iloc[-1:]
    trail = (seg["close"].cummax() - ATR_MULT * seg["atr14"]).cummax()
    val = trail.iloc[-1]
    return None if pd.isna(val) else round(float(val), 2)
