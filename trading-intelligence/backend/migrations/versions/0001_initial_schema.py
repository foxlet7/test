"""Initial schema: reference data, market data hypertables, signals, ledger, audit.

Revision ID: 0001
"""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

# Tables that may never be updated or deleted. Corrections are new rows.
IMMUTABLE_TABLES = [
    "observations",
    "model_predictions",
    "strategy_configs",
    "signals",
    "signal_events",
    "risk_events",
    "ledger_events",
    "manual_executions",
    "fees",
    "audit_log",
]

SCHEMA = r"""
CREATE EXTENSION IF NOT EXISTS timescaledb;

-- ---------- immutability guard ----------
CREATE OR REPLACE FUNCTION forbid_mutation() RETURNS trigger AS $$
BEGIN
  RAISE EXCEPTION 'table % is append-only: % is not allowed', TG_TABLE_NAME, TG_OP
    USING ERRCODE = 'insufficient_privilege';
END;
$$ LANGUAGE plpgsql;

-- ---------- system ----------
CREATE TABLE users (
  id            bigserial PRIMARY KEY,
  username      text NOT NULL UNIQUE,
  password_hash text NOT NULL,
  totp_secret_enc text,
  created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE system_state (
  id          smallint PRIMARY KEY DEFAULT 1 CHECK (id = 1),
  mode        text NOT NULL CHECK (mode IN ('DEVELOPMENT','BACKTEST','PAPER','ADVISORY')),
  buy_blocked boolean NOT NULL DEFAULT false,
  buy_blocked_reason text,
  updated_at  timestamptz NOT NULL DEFAULT now()
);

-- ---------- reference ----------
CREATE TABLE exchanges (
  mic             text PRIMARY KEY,
  name            text NOT NULL,
  tz              text NOT NULL,
  currency        char(3) NOT NULL,
  settlement_days smallint NOT NULL,
  price_limit_pct numeric(6,3)
);

CREATE TABLE market_sessions (
  exchange_mic text NOT NULL REFERENCES exchanges(mic),
  date         date NOT NULL,
  session_type text NOT NULL CHECK (session_type IN
    ('PRE','OPEN_AUCTION','CONTINUOUS','CLOSE_AUCTION','POST','AFTER_HOURS','HOLIDAY')),
  opens_at     timestamptz,
  closes_at    timestamptz,
  source       text NOT NULL,
  PRIMARY KEY (exchange_mic, date, session_type)
);

CREATE TABLE securities (
  id           bigserial PRIMARY KEY,
  exchange_mic text NOT NULL REFERENCES exchanges(mic),
  symbol       text NOT NULL,
  name_en      text,
  name_ar      text,
  isin         text,
  sector       text,
  currency     char(3) NOT NULL,
  listed_on    date,
  delisted_on  date,
  UNIQUE (exchange_mic, symbol)
);

CREATE TABLE providers (
  id            smallserial PRIMARY KEY,
  name          text NOT NULL UNIQUE,
  plan          text,
  is_delayed    boolean NOT NULL,
  is_official   boolean NOT NULL,
  licence_notes text
);

CREATE TABLE corporate_actions (
  id          bigserial PRIMARY KEY,
  security_id bigint NOT NULL REFERENCES securities(id),
  type        text NOT NULL CHECK (type IN ('SPLIT','DIVIDEND','RIGHTS','OTHER')),
  ex_date     date NOT NULL,
  ratio       numeric(20,10),
  amount      numeric(20,6),
  currency    char(3),
  source      text NOT NULL,
  received_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (security_id, type, ex_date, source)
);

CREATE TABLE currency_rates (
  pair   text NOT NULL,
  ts     timestamptz NOT NULL,
  rate   numeric(20,10) NOT NULL CHECK (rate > 0),
  source text NOT NULL,
  PRIMARY KEY (pair, ts, source)
);

-- ---------- market data (hypertables) ----------
CREATE TABLE candles (
  security_id bigint NOT NULL REFERENCES securities(id),
  interval    text NOT NULL CHECK (interval IN ('1m','5m','15m','30m','60m','1d','1w','1mo')),
  ts          timestamptz NOT NULL,
  open        numeric(20,6) NOT NULL,
  high        numeric(20,6) NOT NULL,
  low         numeric(20,6) NOT NULL,
  close       numeric(20,6) NOT NULL,
  volume      numeric(24,4),
  value       numeric(24,4),
  adjusted    boolean NOT NULL DEFAULT false,
  source      text NOT NULL,
  event_ts    timestamptz NOT NULL,
  received_ts timestamptz NOT NULL DEFAULT now(),
  is_delayed  boolean NOT NULL,
  quality     text NOT NULL DEFAULT 'OK' CHECK (quality IN ('OK','SUSPECT','INVALID','UNVERIFIED')),
  CHECK (high >= low AND high >= open AND high >= close AND low <= open AND low <= close),
  PRIMARY KEY (security_id, interval, ts, source, adjusted)
);
SELECT create_hypertable('candles', 'ts', chunk_time_interval => INTERVAL '90 days');

CREATE TABLE quotes (
  security_id bigint NOT NULL REFERENCES securities(id),
  ts          timestamptz NOT NULL,
  bid         numeric(20,6),
  ask         numeric(20,6),
  bid_size    numeric(24,4),
  ask_size    numeric(24,4),
  last        numeric(20,6),
  source      text NOT NULL,
  received_ts timestamptz NOT NULL DEFAULT now(),
  is_delayed  boolean NOT NULL,
  quality     text NOT NULL DEFAULT 'OK',
  PRIMARY KEY (security_id, ts, source)
);
SELECT create_hypertable('quotes', 'ts', chunk_time_interval => INTERVAL '7 days');

CREATE TABLE provider_health (
  provider_id  smallint NOT NULL REFERENCES providers(id),
  ts           timestamptz NOT NULL DEFAULT now(),
  status       text NOT NULL CHECK (status IN ('UP','DEGRADED','DOWN')),
  latency_ms   integer,
  error_code   text,
  ws_connected boolean,
  PRIMARY KEY (provider_id, ts)
);
SELECT create_hypertable('provider_health', 'ts', chunk_time_interval => INTERVAL '30 days');

-- ---------- research ----------
CREATE TABLE news_items (
  id            bigserial PRIMARY KEY,
  source        text NOT NULL,
  url           text NOT NULL UNIQUE,
  published_at  timestamptz,
  received_at   timestamptz NOT NULL DEFAULT now(),
  security_ids  bigint[] NOT NULL DEFAULT '{}',
  headline      text NOT NULL,
  credibility   text NOT NULL DEFAULT 'UNRATED',
  is_ai_summary boolean NOT NULL DEFAULT false
);

CREATE TABLE observations (
  id            bigserial PRIMARY KEY,
  agent         text NOT NULL,
  agent_version text NOT NULL,
  security_id   bigint REFERENCES securities(id),
  ts            timestamptz NOT NULL,
  score         numeric(6,4) CHECK (score BETWEEN -1 AND 1),
  confidence    numeric(6,4) CHECK (confidence BETWEEN 0 AND 1),
  abstained     boolean NOT NULL DEFAULT false,
  evidence      jsonb NOT NULL DEFAULT '[]',
  data_refs     jsonb NOT NULL DEFAULT '[]',
  created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE model_predictions (
  id            bigserial PRIMARY KEY,
  model_id      text NOT NULL,
  model_version text NOT NULL,
  security_id   bigint REFERENCES securities(id),
  ts            timestamptz NOT NULL,
  horizon       text NOT NULL,
  prediction    jsonb NOT NULL,
  created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE strategy_configs (
  strategy    text NOT NULL,
  version     integer NOT NULL,
  market      text NOT NULL,
  params      jsonb NOT NULL,
  status      text NOT NULL CHECK (status IN
    ('RESEARCH','BACKTEST_PASSED','PAPER','PAPER_PASSED','ADVISORY','SUSPENDED','RETIRED')),
  approved_by text,
  approved_at timestamptz,
  created_at  timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (strategy, version, market)
);

-- ---------- signals & risk ----------
CREATE TABLE signals (
  signal_id        text PRIMARY KEY,
  type             text NOT NULL CHECK (type IN
    ('BUY','SELL','PARTIAL_SELL','HOLD','WATCHLIST','NO_TRADE','EXPIRED')),
  security_id      bigint REFERENCES securities(id),
  mode             text NOT NULL,
  strategy         text,
  strategy_version integer,
  created_at       timestamptz NOT NULL DEFAULT now(),
  expires_at       timestamptz,
  price            numeric(20,6),
  price_ts         timestamptz,
  freshness_ms     bigint,
  is_delayed       boolean,
  entry_low        numeric(20,6),
  entry_high       numeric(20,6),
  stop             numeric(20,6),
  target1          numeric(20,6),
  target2          numeric(20,6),
  qty              numeric(20,6),
  capital          numeric(20,6),
  max_loss         numeric(20,6),
  currency         char(3),
  exp_net_return   numeric(20,6),
  rr_net           numeric(10,4),
  confidence       numeric(6,4),
  validation_ref   text,
  payload          jsonb NOT NULL DEFAULT '{}',
  CHECK (type <> 'BUY' OR (stop IS NOT NULL AND target1 IS NOT NULL AND qty > 0
                          AND expires_at IS NOT NULL AND price_ts IS NOT NULL))
);

CREATE TABLE signal_events (
  id        bigserial PRIMARY KEY,
  signal_id text NOT NULL REFERENCES signals(signal_id),
  ts        timestamptz NOT NULL DEFAULT now(),
  event     text NOT NULL CHECK (event IN ('PUBLISHED','ACKNOWLEDGED','DISMISSED',
            'EXECUTED_MANUAL','EXPIRED','INVALIDATED')),
  reason    text
);

CREATE TABLE risk_events (
  id                bigserial PRIMARY KEY,
  ts                timestamptz NOT NULL DEFAULT now(),
  rule              text NOT NULL,
  severity          text NOT NULL CHECK (severity IN ('INFO','WARN','BLOCK')),
  details           jsonb NOT NULL DEFAULT '{}',
  blocked_signal_id text
);

CREATE TABLE scan_outcomes (
  id               bigserial PRIMARY KEY,
  ts               timestamptz NOT NULL DEFAULT now(),
  strategy         text NOT NULL,
  market           text NOT NULL,
  candidates       integer NOT NULL,
  approved         integer NOT NULL,
  rejected_reasons jsonb NOT NULL DEFAULT '{}'
);

-- ---------- portfolio ledger ----------
CREATE TABLE accounts (
  id       smallserial PRIMARY KEY,
  name     text NOT NULL UNIQUE,
  broker   text NOT NULL,
  currency char(3) NOT NULL,
  kind     text NOT NULL CHECK (kind IN ('PAPER','REAL'))
);

CREATE TABLE ledger_events (
  id            bigserial PRIMARY KEY,
  account_id    smallint NOT NULL REFERENCES accounts(id),
  ts            timestamptz NOT NULL,
  type          text NOT NULL CHECK (type IN
    ('DEPOSIT','WITHDRAW','FX','BUY','SELL','FEE','DIVIDEND','CORRECTION')),
  security_id   bigint REFERENCES securities(id),
  qty           numeric(20,6),
  price         numeric(20,6),
  amount        numeric(20,6) NOT NULL,
  currency      char(3) NOT NULL,
  fx_rate       numeric(20,10),
  ref_signal_id text REFERENCES signals(signal_id),
  ref_event_id  bigint REFERENCES ledger_events(id),
  note          text,
  created_at    timestamptz NOT NULL DEFAULT now(),
  CHECK (type <> 'CORRECTION' OR ref_event_id IS NOT NULL)
);

CREATE TABLE manual_executions (
  id          bigserial PRIMARY KEY,
  signal_id   text REFERENCES signals(signal_id),
  account_id  smallint NOT NULL REFERENCES accounts(id),
  side        text NOT NULL CHECK (side IN ('BUY','SELL')),
  qty         numeric(20,6) NOT NULL CHECK (qty > 0),
  price       numeric(20,6) NOT NULL CHECK (price > 0),
  fees        numeric(20,6) NOT NULL DEFAULT 0,
  currency    char(3) NOT NULL,
  executed_at timestamptz NOT NULL,
  entered_at  timestamptz NOT NULL DEFAULT now(),
  note        text
);

CREATE TABLE fees (
  id              bigserial PRIMARY KEY,
  ledger_event_id bigint NOT NULL REFERENCES ledger_events(id),
  kind            text NOT NULL CHECK (kind IN ('COMMISSION','EXCHANGE','CLEARING','VAT','FX','OTHER')),
  amount          numeric(20,6) NOT NULL,
  currency        char(3) NOT NULL
);

-- ---------- backtest / paper ----------
CREATE TABLE backtest_runs (
  id                 bigserial PRIMARY KEY,
  strategy           text NOT NULL,
  version            integer NOT NULL,
  data_snapshot_hash text NOT NULL,
  cost_model         jsonb NOT NULL,
  period_start       date NOT NULL,
  period_end         date NOT NULL,
  windows            jsonb NOT NULL DEFAULT '[]',
  metrics            jsonb NOT NULL DEFAULT '{}',
  code_commit        text NOT NULL,
  created_at         timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE backtest_trades (
  id          bigserial PRIMARY KEY,
  run_id      bigint NOT NULL REFERENCES backtest_runs(id) ON DELETE CASCADE,
  security_id bigint NOT NULL REFERENCES securities(id),
  entry_ts    timestamptz NOT NULL,
  exit_ts     timestamptz,
  qty         numeric(20,6) NOT NULL,
  entry       numeric(20,6) NOT NULL,
  exit        numeric(20,6),
  fees        numeric(20,6) NOT NULL,
  pnl         numeric(20,6),
  reason      text
);

CREATE TABLE paper_orders (
  id          bigserial PRIMARY KEY,
  signal_id   text REFERENCES signals(signal_id),
  security_id bigint NOT NULL REFERENCES securities(id),
  side        text NOT NULL CHECK (side IN ('BUY','SELL')),
  qty         numeric(20,6) NOT NULL,
  limit_price numeric(20,6),
  created_at  timestamptz NOT NULL DEFAULT now(),
  status      text NOT NULL DEFAULT 'OPEN'
);

CREATE TABLE paper_fills (
  id       bigserial PRIMARY KEY,
  order_id bigint NOT NULL REFERENCES paper_orders(id),
  ts       timestamptz NOT NULL,
  qty      numeric(20,6) NOT NULL,
  price    numeric(20,6) NOT NULL,
  fees     numeric(20,6) NOT NULL
);

-- ---------- operations ----------
CREATE TABLE notifications (
  id        bigserial PRIMARY KEY,
  signal_id text REFERENCES signals(signal_id),
  channel   text NOT NULL,
  dedup_key text NOT NULL UNIQUE,
  sent_at   timestamptz,
  status    text NOT NULL DEFAULT 'PENDING',
  error     text
);

CREATE TABLE audit_log (
  id     bigserial PRIMARY KEY,
  ts     timestamptz NOT NULL DEFAULT now(),
  actor  text NOT NULL,
  action text NOT NULL,
  entity text,
  before jsonb,
  after  jsonb
);

-- ---------- derived views (positions come from the ledger, never stored) ----------
CREATE VIEW positions_v AS
SELECT account_id, security_id, currency,
       SUM(CASE WHEN type='BUY' THEN qty WHEN type='SELL' THEN -qty ELSE 0 END) AS qty
FROM ledger_events
WHERE type IN ('BUY','SELL')
GROUP BY account_id, security_id, currency
HAVING SUM(CASE WHEN type='BUY' THEN qty WHEN type='SELL' THEN -qty ELSE 0 END) <> 0;

CREATE VIEW cash_balances_v AS
SELECT account_id, currency, SUM(amount) AS balance
FROM ledger_events
GROUP BY account_id, currency;

-- ---------- seed reference data ----------
INSERT INTO exchanges (mic, name, tz, currency, settlement_days, price_limit_pct) VALUES
  ('XNAS', 'NASDAQ', 'America/New_York', 'USD', 1, NULL),
  ('XNYS', 'New York Stock Exchange', 'America/New_York', 'USD', 1, NULL),
  ('XSAU', 'Saudi Exchange (Tadawul)', 'Asia/Riyadh', 'SAR', 2, 10.000);

INSERT INTO providers (name, plan, is_delayed, is_official, licence_notes) VALUES
  ('yahoo', 'public', true, false, 'Unofficial public endpoint; best effort; no SLA; cross-check required'),
  ('sec_edgar', 'public', false, true, 'Official SEC data; declared User-Agent; fair-access rate limit'),
  ('argaam_rss', 'public', true, false, 'Public RSS headlines; link to source'),
  ('twelvedata', 'basic', false, false, 'Free key; 8 credits/min; personal non-display use'),
  ('massive', 'basic', true, false, 'Free key; EOD only; 5 calls/min; individual use');

INSERT INTO accounts (name, broker, currency, kind) VALUES
  ('paper-SAR', 'PAPER', 'SAR', 'PAPER'),
  ('paper-USD', 'PAPER', 'USD', 'PAPER'),
  ('alrajhi-SAR', 'Al Rajhi Capital', 'SAR', 'REAL'),
  ('alrajhi-USD', 'Al Rajhi Capital', 'USD', 'REAL');
"""


def upgrade() -> None:
    op.execute(SCHEMA)
    for table in IMMUTABLE_TABLES:
        op.execute(
            f"CREATE TRIGGER {table}_append_only BEFORE UPDATE OR DELETE ON {table} "
            f"FOR EACH ROW EXECUTE FUNCTION forbid_mutation();"
        )
        # TRUNCATE bypasses row triggers, so block it with a statement trigger too.
        op.execute(
            f"CREATE TRIGGER {table}_no_truncate BEFORE TRUNCATE ON {table} "
            f"FOR EACH STATEMENT EXECUTE FUNCTION forbid_mutation();"
        )


def downgrade() -> None:
    raise RuntimeError("Downgrading the initial schema would destroy the immutable ledger. Refused.")
