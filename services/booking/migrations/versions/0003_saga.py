"""Add what the saga needs: progress, payment request, inbox and dead letters."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def _now(name: str) -> sa.Column[sa.DateTime]:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())


def upgrade() -> None:
    op.add_column(
        "bookings", sa.Column("steps", JSONB(), nullable=False, server_default=sa.text("'{}'"))
    )
    op.add_column(
        "bookings",
        sa.Column(
            "waiting_for", sa.ARRAY(sa.String()), nullable=False, server_default=sa.text("'{}'")
        ),
    )
    op.add_column("bookings", sa.Column("payment_key", sa.Uuid()))
    op.add_column("bookings", sa.Column("card_last4", sa.String()))
    op.create_table(
        "inbox",
        sa.Column("message_id", sa.Uuid(), primary_key=True),
        sa.Column("topic", sa.String(), nullable=False),
        _now("processed_at"),
    )
    op.create_table(
        "dlq_messages",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), primary_key=True),
        sa.Column("topic", sa.String(), nullable=False),
        sa.Column("key", sa.String(), nullable=False),
        sa.Column("value", sa.String(), nullable=False),
        sa.Column("error", sa.String(), nullable=False),
        _now("failed_at"),
        sa.Column("redriven_at", sa.DateTime(timezone=True)),
    )


def downgrade() -> None:
    op.drop_table("dlq_messages")
    op.drop_table("inbox")
    for column in ("card_last4", "payment_key", "waiting_for", "steps"):
        op.drop_column("bookings", column)
