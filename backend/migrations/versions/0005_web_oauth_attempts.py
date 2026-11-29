"""Persist one-time browser-bound Authorization Code/PKCE attempts."""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "web_oauth_attempts",
        sa.Column("digest", sa.String(64), primary_key=True),
        sa.Column("binding", sa.String(80), nullable=False),
        sa.Column("verifier", sa.String(128), nullable=False),
        sa.Column("client_id", sa.String(255), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_web_oauth_attempts_binding", "web_oauth_attempts", ["binding"])
    op.create_index("ix_web_oauth_attempts_expires_at", "web_oauth_attempts", ["expires_at"])


def downgrade() -> None:
    op.drop_table("web_oauth_attempts")
