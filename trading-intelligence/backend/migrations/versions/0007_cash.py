"""Investor-reported cash per currency (for portfolio sizing).

Revision ID: 0007
"""

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE cash_balances (
          currency   char(3) PRIMARY KEY,
          amount     numeric(20,6) NOT NULL CHECK (amount >= 0),
          updated_at timestamptz NOT NULL DEFAULT now()
        );
        """
    )


def downgrade() -> None:
    raise RuntimeError("Downgrade not supported.")
