"""Distinguish browser sessions from mobile sessions."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "sessions", sa.Column("transport", sa.String(10), nullable=False, server_default="mobile")
    )


def downgrade() -> None:
    op.drop_column("sessions", "transport")
