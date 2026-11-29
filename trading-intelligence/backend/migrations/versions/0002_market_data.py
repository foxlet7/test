"""Market-data collection: NYSE Arca, security metadata, data-quality events.

Revision ID: 0002
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        INSERT INTO exchanges (mic, name, tz, currency, settlement_days, price_limit_pct)
        VALUES ('ARCX', 'NYSE Arca', 'America/New_York', 'USD', 1, NULL);

        ALTER TABLE securities
          ADD COLUMN instrument_type text NOT NULL DEFAULT 'EQUITY'
            CHECK (instrument_type IN ('EQUITY','ETF')),
          ADD COLUMN is_benchmark boolean NOT NULL DEFAULT false,
          ADD COLUMN active boolean NOT NULL DEFAULT true,
          ADD COLUMN verified_at timestamptz;

        CREATE TABLE data_quality_events (
          id          bigserial PRIMARY KEY,
          ts          timestamptz NOT NULL DEFAULT now(),
          security_id bigint REFERENCES securities(id),
          source      text NOT NULL,
          check_name  text NOT NULL,
          severity    text NOT NULL CHECK (severity IN ('INFO','WARN','ERROR')),
          session     date,
          detail      text
        );
        CREATE INDEX data_quality_events_ts ON data_quality_events (ts DESC);
        CREATE TRIGGER data_quality_events_append_only BEFORE UPDATE OR DELETE ON data_quality_events
          FOR EACH ROW EXECUTE FUNCTION forbid_mutation();
        CREATE TRIGGER data_quality_events_no_truncate BEFORE TRUNCATE ON data_quality_events
          FOR EACH STATEMENT EXECUTE FUNCTION forbid_mutation();

        CREATE INDEX candles_latest ON candles (security_id, interval, ts DESC);
        """
    )


def downgrade() -> None:
    raise RuntimeError("Downgrade not supported: data_quality_events is append-only.")
