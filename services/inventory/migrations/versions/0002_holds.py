"""Create holds and link seats to them."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "holds",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("booking_id", sa.Uuid(), nullable=False, unique=True),
        sa.Column("event_id", sa.Uuid(), sa.ForeignKey("event_sales.event_id"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("seat_ids", sa.ARRAY(sa.Uuid()), nullable=False),
        sa.Column("amount_cents", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(), nullable=False, server_default="ACTIVE"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint(
            "status IN ('ACTIVE', 'CONFIRMED', 'RELEASED', 'EXPIRED')", name="ck_holds_status"
        ),
    )
    op.create_index(
        "ix_holds_active_expiry",
        "holds",
        ["expires_at"],
        postgresql_where=sa.text("status = 'ACTIVE'"),
    )
    op.add_column("seats", sa.Column("hold_id", sa.Uuid(), sa.ForeignKey("holds.id")))
    op.create_index("ix_seats_hold_id", "seats", ["hold_id"])
    op.create_check_constraint(
        "ck_seats_hold", "seats", "(status = 'AVAILABLE') = (hold_id IS NULL)"
    )


def downgrade() -> None:
    op.drop_constraint("ck_seats_hold", "seats")
    op.drop_index("ix_seats_hold_id", "seats")
    op.drop_column("seats", "hold_id")
    op.drop_table("holds")
