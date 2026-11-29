"""Telegram: notification bodies and retries, and the link to the investor's chat.

Revision ID: 0003
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE notifications
          ADD COLUMN body text,
          ADD COLUMN created_at timestamptz NOT NULL DEFAULT now(),
          ADD COLUMN attempts smallint NOT NULL DEFAULT 0,
          ADD CONSTRAINT notifications_status_chk CHECK (status IN ('PENDING','SENT','FAILED','SKIPPED'));
        CREATE INDEX notifications_pending ON notifications (created_at) WHERE status = 'PENDING';

        -- One row: which Telegram chat belongs to the investor. Only that chat is ever answered.
        CREATE TABLE telegram_link (
          id              smallint PRIMARY KEY DEFAULT 1 CHECK (id = 1),
          bot_username    text,
          chat_id         bigint,
          linked_at       timestamptz,
          pairing_code    text,
          code_created_at timestamptz,
          update_offset   bigint NOT NULL DEFAULT 0
        );
        INSERT INTO telegram_link (id) VALUES (1);
        """
    )


def downgrade() -> None:
    raise RuntimeError("Downgrade not supported.")
