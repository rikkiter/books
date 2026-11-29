"""Persist anonymous web login contexts and constrain session transports."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_check_constraint("transport", "sessions", "transport IN ('mobile', 'web')")
    op.create_table(
        "web_login_contexts",
        sa.Column("digest", sa.String(64), primary_key=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_web_login_contexts_expires_at", "web_login_contexts", ["expires_at"])


def downgrade() -> None:
    # A later downgrade of 0003 must not turn live web credentials into mobile ones.
    op.execute("UPDATE sessions SET revoked_at = CURRENT_TIMESTAMP WHERE transport = 'web'")
    op.drop_table("web_login_contexts")
    op.drop_constraint(op.f("ck_sessions_transport"), "sessions", type_="check")
