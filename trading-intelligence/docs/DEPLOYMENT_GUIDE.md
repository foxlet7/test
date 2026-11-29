# Deployment Guide: Windows laptop

Target: the investor's Windows laptop (16 GB RAM). Everything runs in Docker and is reachable
only from the laptop itself (127.0.0.1).

## One-time setup

1. Install **Docker Desktop for Windows** from https://www.docker.com/products/docker-desktop/.
   Accept the WSL 2 option when asked. Restart Windows if prompted.
2. Open Docker Desktop once and wait until it shows "Engine running".
   - Settings → Resources: give Docker about **6 GB memory**. The stack is limited to about 3.2 GB.
   - Settings → General: tick **"Start Docker Desktop when you sign in"**.
3. Download this project folder (`trading-intelligence`) to e.g. `C:\trading-intelligence`.
4. Windows power settings (Settings → System → Power): when plugged in, set
   **"Make my device sleep after" → Never**. The system monitors only while the laptop is awake.

## Daily use

| Action | How |
|---|---|
| Start | Double-click `start.bat`. The first start downloads and builds, which takes several minutes |
| Stop | Double-click `stop.bat`. Data is kept |
| Status | Open http://127.0.0.1:8000/health |
| Back up | Double-click `backup.bat`. Then copy the `backups` folder to an external drive or OneDrive |
| Restore | `restore.bat backups\trading-YYYYMMDD-HHMM.dump` (asks you to type YES) |
| Run tests | Double-click `test.bat` while the system is running |

The first start creates `.env` with a random database password. Keep that file. Never share it,
and never commit it to git.

## What runs

| Service | Purpose | Memory limit |
|---|---|---|
| `db` | PostgreSQL 16 + TimescaleDB 2.17.2 | 2 GB |
| `redis` | Queue and cache | 384 MB |
| `api` | FastAPI backend. Applies database migrations on start | 768 MB |

| `collector` | Downloads prices from free sources, checks them, stores them | 768 MB |
| `notifier` | Your private Telegram bot: alerts and the /status command | 256 MB |

On the first start the collector downloads 10 years of daily prices for the 62 default stocks.
That takes about 2–5 minutes, then it keeps everything up to date on its own. Check progress at
http://127.0.0.1:8000/api/securities and http://127.0.0.1:8000/api/data/health.

## Telegram alerts (one-time setup, about 2 minutes)

1. In Telegram on your phone, open **@BotFather** (blue checkmark), send `/newbot`, choose a
   name and a username ending in `bot`. BotFather replies with a **token**.
2. Open `.env` in the project folder with Notepad and add one line at the end:
   `TELEGRAM_BOT_TOKEN=<the token>` (no spaces, no quotes). Save. **Never share the token.**
3. Run `stop.bat`, then `start.bat`.
4. Open http://127.0.0.1:8000. The **Telegram alerts** box shows a QR code. Scan it with your
   phone camera, and Telegram opens your bot. Press **Start** and you get "Connected ✅".
5. Press **Send test message** on the status page to confirm.

Only the Telegram account that used the one-time link is ever answered. If you change phone,
press **Disconnect** on the status page and connect again.

## Updating to a new version

1. Double-click `stop.bat`.
2. Extract the new zip **into the same place**, choosing "Replace" for existing files. Your
   `.env` file is not in the zip, so your password and data are kept. **Never delete `.env`**:
   the database was created with that password.
3. Double-click `start.bat`. It rebuilds what changed and applies database updates automatically.

## Verification status

- The Docker stack, migrations, backup and restore were tested on Linux (the build server) on 2026-11-29.
- **The `.bat` scripts have not yet been run on Windows.** Their database commands were
  executed and verified on Linux exactly as written, but the Windows-specific parts (PowerShell
  password generation, the health-wait loop) are untested until the first run on the laptop.
  Please report any error message they show.
