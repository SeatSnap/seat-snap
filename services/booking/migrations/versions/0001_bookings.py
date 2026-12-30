"""Create bookings."""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "bookings",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("idempotency_key", sa.Uuid(), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("seat_ids", sa.ARRAY(sa.Uuid()), nullable=False),
        sa.Column("status", sa.String(), nullable=False, server_default="PENDING"),
        sa.Column("hold_id", sa.Uuid()),
        sa.Column("hold_expires_at", sa.DateTime(timezone=True)),
        sa.Column("amount_cents", sa.Integer()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("user_id", "idempotency_key", name="uq_bookings_idempotency_key"),
        sa.CheckConstraint(
            "status IN ('PENDING', 'SEATS_HELD', 'PAYMENT_REQUESTED', 'PAID',"
            " 'SEATS_CONFIRMED', 'CONFIRMED', 'COMPENSATING', 'CANCELLED')",
            name="ck_bookings_status",
        ),
    )


def downgrade() -> None:
    op.drop_table("bookings")
