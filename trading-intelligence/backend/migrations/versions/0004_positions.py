"""Investor's own positions: stop-loss / target levels, and who added a security.

Revision ID: 0004
"""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE securities ADD COLUMN added_by text NOT NULL DEFAULT 'seed';

        -- Price levels the investor sets for a holding. Changing one cancels the old row
        -- (kept for history); a triggered level is never re-armed silently.
        CREATE TABLE position_levels (
          id           bigserial PRIMARY KEY,
          security_id  bigint NOT NULL REFERENCES securities(id),
          kind         text NOT NULL CHECK (kind IN ('STOP','TARGET')),
          price        numeric(20,6) NOT NULL CHECK (price > 0),
          created_at   timestamptz NOT NULL DEFAULT now(),
          triggered_at timestamptz,
          trigger_price numeric(20,6),
          cancelled_at timestamptz
        );
        CREATE UNIQUE INDEX position_levels_one_active
          ON position_levels (security_id, kind) WHERE triggered_at IS NULL AND cancelled_at IS NULL;
        """
    )


def downgrade() -> None:
    raise RuntimeError("Downgrade not supported.")
