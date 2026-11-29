# API Documentation

Base URL: `http://127.0.0.1:8000` (local only). Interactive docs: `/docs`.

| Method | Path | Description |
|---|---|---|
| GET | `/health` | 200 when the database, TimescaleDB and Redis are OK, otherwise 503. Includes the current mode |
| GET | `/api/system/mode` | Current operating mode |
| POST | `/api/system/mode` | Body `{"mode": "PAPER", "reason": "..."}`. Unknown or disallowed transitions return 409. Every change is written to the append-only audit log |

Authentication is not yet required, because the API is bound to 127.0.0.1. Login with 2FA arrives
with the dashboard (M8).
