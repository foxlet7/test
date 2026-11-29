# API Documentation

Base URL: `http://127.0.0.1:8000` (local only). Interactive docs: `/docs`.

| Method | Path | Description |
|---|---|---|
| GET | `/health` | 200 when the database, TimescaleDB and Redis are OK, otherwise 503. Includes the current mode |
| GET | `/api/system/mode` | Current operating mode |
| POST | `/api/system/mode` | Body `{"mode": "PAPER", "reason": "..."}`. Unknown or disallowed transitions return 409. Every change is written to the append-only audit log |

| GET | `/api/markets/status` | US and Saudi market open/closed, next open or close in Riyadh time |
| GET | `/api/securities?market=US\|SA` | Watch universe with number of daily bars and last bar time |
| GET | `/api/securities/{mic}/{symbol}/daily?limit=100` | Daily bars (oldest first) with quality label and source. e.g. `/api/securities/XNAS/AAPL/daily`, `/api/securities/XSAU/2222/daily` |
| GET | `/api/data/health` | Collector heartbeat, latest provider status, data-quality warnings in the last 24 h |

Quality labels: `UNVERIFIED` (single free source, passed checks), `SUSPECT` (failed a check;
strategies must skip it). `OK` is reserved for prices confirmed by a second source (M3-04).

Authentication is not yet required, because the API is bound to 127.0.0.1. Login with 2FA arrives
with the dashboard (M8).
