"""Match the contract's integer quantity without imposing an int32 maximum."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("inventory", "quantity", type_=sa.Numeric(scale=0), existing_type=sa.Integer())
    op.create_check_constraint("quantity_integer", "inventory", "quantity = trunc(quantity)")


def downgrade() -> None:
    # PostgreSQL rejects values outside int32 rather than truncating stock silently.
    op.drop_constraint(op.f("ck_inventory_quantity_integer"), "inventory", type_="check")
    op.alter_column("inventory", "quantity", type_=sa.Integer(), existing_type=sa.Numeric(scale=0))
