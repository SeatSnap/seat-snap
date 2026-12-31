"""Create event_sales and seats."""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "event_sales",
        sa.Column("event_id", sa.Uuid(), primary_key=True),
        sa.Column("on_sale_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "seats",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("event_id", sa.Uuid(), sa.ForeignKey("event_sales.event_id"), nullable=False),
        sa.Column("section", sa.String(), nullable=False),
        sa.Column("row", sa.String(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("price_cents", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(), nullable=False, server_default="AVAILABLE"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.UniqueConstraint("event_id", "section", "row", "number", name="uq_seats_position"),
        sa.CheckConstraint("status IN ('AVAILABLE', 'HELD', 'SOLD')", name="ck_seats_status"),
        sa.CheckConstraint("price_cents > 0", name="ck_seats_price"),
    )


def downgrade() -> None:
    op.drop_table("seats")
    op.drop_table("event_sales")
