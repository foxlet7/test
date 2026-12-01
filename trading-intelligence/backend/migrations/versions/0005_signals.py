"""Recommendation engine: practice positions, one scan per session, targets optional.

Revision ID: 0005
"""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        -- Trend rules have a trailing stop and no fixed target: a BUY needs a stop, size, expiry and price time.
        ALTER TABLE signals DROP CONSTRAINT signals_check;
        ALTER TABLE signals ADD CONSTRAINT signals_buy_complete CHECK (
          type <> 'BUY' OR (stop IS NOT NULL AND qty > 0 AND expires_at IS NOT NULL AND price_ts IS NOT NULL
                            AND entry_high IS NOT NULL AND stop < entry_high));

        -- One scan per strategy, market and session (no duplicate recommendations).
        ALTER TABLE scan_outcomes ADD COLUMN session date;
        CREATE UNIQUE INDEX scan_outcomes_once ON scan_outcomes (strategy, market, session);

        -- Practice (paper) positions opened from practice BUY signals.
        CREATE TABLE practice_positions (
          signal_id   text PRIMARY KEY REFERENCES signals(signal_id),
          security_id bigint NOT NULL REFERENCES securities(id),
          status      text NOT NULL CHECK (status IN ('PENDING','OPEN','CLOSED','EXPIRED')),
          qty         numeric(20,6) NOT NULL,
          entry_high  numeric(20,6) NOT NULL,
          entry_price numeric(20,6),
          entry_date  date,
          stop0       numeric(20,6),
          stop        numeric(20,6),
          high_close  numeric(20,6),
          held        integer NOT NULL DEFAULT 0,
          fees        numeric(20,6) NOT NULL DEFAULT 0,
          exit_price  numeric(20,6),
          exit_date   date,
          exit_reason text,
          last_bar    date,
          currency    char(3) NOT NULL
        );
        """
    )


def downgrade() -> None:
    raise RuntimeError("Downgrade not supported.")
