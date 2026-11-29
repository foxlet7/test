# Security and Execution Policy

## Execution policy (hard)

- The platform is **advisory only**. No code path submits real orders. The code contains no
  LIVE_AUTO mode, and the `BrokerPort` exposes no order-submission method.
- No broker passwords are stored. No unofficial broker APIs, scraping or browser automation.
- Every real trade is entered manually by the investor and recorded in the immutable ledger.
- The active mode (DEVELOPMENT / BACKTEST / PAPER / ADVISORY) is shown on every page and in every
  alert.

## Infrastructure

**Current target: the investor's laptop.** All services bind to `127.0.0.1`. No ports are opened to
the internet, and Caddy, TLS and the firewall rules below apply only if the system later moves to a VPS.
Secrets live in a local `.env` file excluded from git. Database backups are copied to an external
drive or a personal cloud folder.

### If later moved to a VPS

- SSH key authentication only. Password login and root login are disabled.
- Firewall (ufw / provider firewall) allows only 22, from a restricted IP if possible, plus 80
  and 443.
- Caddy terminates TLS. Postgres and Redis bind to the internal Docker network only.
- Unattended security upgrades. Container images pinned by digest.
- Secrets (API keys, Telegram token) live in a root-only `.env` file excluded from git, or in
  Docker secrets. No secrets in the repository. A secret scan runs in CI.
- Single-user web login with argon2id and TOTP 2FA. Session cookies are HttpOnly, Secure and
  SameSite=Strict.
- Daily encrypted `pg_dump` to off-site object storage, with 30-day retention and a monthly
  restore test.
- Telegram bot accepts commands only from the investor's chat ID. Inline-button callbacks are
  signed.

## Telegram

- The bot token lives only in `.env`. It is a SecretStr in the config, never returned by any API,
  and the HTTP client's URL logging is silenced because Telegram puts the token in every URL.
  Every error text is scrubbed of the token (tested).
- Pairing uses a one-time random code shown only on the local status page (QR / t.me link).
  Before pairing, nothing except a "how to connect" hint is answered. After pairing, messages
  from any other chat are ignored and logged. Link and unlink are audit-logged.
- Outgoing alerts go through a queue with unique keys (no duplicates). Sends are retried up to 5 times.

## Application

- All external input (provider payloads, news text) is validated with Pydantic and treated as
  untrusted. News text sent to the LLM is passed as data, and the LLM's output cannot trigger
  actions.
- Audit log for logins, configuration changes, mode changes and ledger corrections.
- Dependency scanning (pip-audit, npm audit) and static analysis (bandit, ruff) in CI.
