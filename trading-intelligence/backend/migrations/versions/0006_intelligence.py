"""Investment intelligence: point-in-time fundamentals, filings, sectors, decision journal.

Revision ID: 0006
"""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE securities ADD COLUMN cik bigint, ADD COLUMN sic text;  -- `sector` exists since 0001

        -- Financial statement facts exactly as filed (point in time: `filed` is when it became public).
        CREATE TABLE fundamentals (
          security_id  bigint NOT NULL REFERENCES securities(id),
          metric       text NOT NULL,
          period_start date,
          period_end   date NOT NULL,
          value        numeric(28,4) NOT NULL,
          filed        date NOT NULL,
          form         text,
          source       text NOT NULL DEFAULT 'sec_edgar',
          PRIMARY KEY (security_id, metric, period_end, filed, value)
        );
        CREATE INDEX fundamentals_lookup ON fundamentals (security_id, metric, filed);

        -- Company filings (catalysts). For 8-K, `items` lists the event types (e.g. 2.02 = results).
        CREATE TABLE filings (
          security_id bigint NOT NULL REFERENCES securities(id),
          accession   text NOT NULL,
          form        text NOT NULL,
          filed       date NOT NULL,
          items       text,
          PRIMARY KEY (security_id, accession)
        );
        CREATE INDEX filings_by_date ON filings (security_id, filed);

        -- Decision journal: every analysis the engine publishes, kept forever for evaluation.
        CREATE TABLE decisions (
          id             bigserial PRIMARY KEY,
          created_at     timestamptz NOT NULL DEFAULT now(),
          session        date NOT NULL,
          market         text NOT NULL,
          security_id    bigint NOT NULL REFERENCES securities(id),
          engine_version text NOT NULL,
          decision       text NOT NULL CHECK (decision IN
            ('STRONG_BUY','BUY','WATCH','HOLD','REDUCE','SELL','AVOID','NO_TRADE')),
          held           boolean NOT NULL,
          score          numeric(6,2) NOT NULL,
          components     jsonb NOT NULL,
          confidence     text NOT NULL,
          price          numeric(20,6) NOT NULL,
          entry_low      numeric(20,6),
          entry_high     numeric(20,6),
          invalidation   numeric(20,6),
          horizon        text,
          expected       jsonb,
          thesis         jsonb NOT NULL,
          UNIQUE (session, market, security_id, engine_version)
        );
        CREATE TRIGGER decisions_append_only BEFORE UPDATE OR DELETE ON decisions
          FOR EACH ROW EXECUTE FUNCTION forbid_mutation();
        CREATE TRIGGER decisions_no_truncate BEFORE TRUNCATE ON decisions
          FOR EACH STATEMENT EXECUTE FUNCTION forbid_mutation();
        """
    )


def downgrade() -> None:
    raise RuntimeError("Downgrade not supported: decisions is append-only.")
