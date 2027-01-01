"""Create payments and the message tables."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def _now(name: str) -> sa.Column[sa.DateTime]:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())


def upgrade() -> None:
    op.create_table(
        "payments",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("booking_id", sa.Uuid(), nullable=False),
        sa.Column("amount_cents", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        _now("created_at"),
        _now("updated_at"),
        sa.UniqueConstraint("booking_id", name="uq_payments_booking"),
        sa.CheckConstraint("amount_cents >= 0", name="ck_payments_amount"),
        sa.CheckConstraint(
            "status IN ('AUTHORIZED', 'DECLINED', 'REFUNDED')", name="ck_payments_status"
        ),
    )
    op.create_table(
        "outbox",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), primary_key=True),
        sa.Column("topic", sa.String(), nullable=False),
        sa.Column("key", sa.String(), nullable=False),
        sa.Column("message", JSONB(), nullable=False),
        _now("created_at"),
        sa.Column("published_at", sa.DateTime(timezone=True)),
    )
    op.create_index(
        "ix_outbox_unpublished", "outbox", ["id"], postgresql_where=sa.text("published_at IS NULL")
    )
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
    for table in ("dlq_messages", "inbox", "outbox", "payments"):
        op.drop_table(table)
