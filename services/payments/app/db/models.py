from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from seatsnap_common.messaging.inbox import DeadLetterMixin, InboxMixin, Tables
from seatsnap_common.messaging.outbox import OutboxMixin
from sqlalchemy import CheckConstraint, DateTime, UniqueConstraint, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class PaymentStatus(StrEnum):
    AUTHORIZED = "AUTHORIZED"
    DECLINED = "DECLINED"
    REFUNDED = "REFUNDED"


class Base(DeclarativeBase):
    pass


class OutboxRow(OutboxMixin, Base):
    """Messages that still have to be sent to Kafka, and the ones already sent."""


class InboxRow(InboxMixin, Base):
    """Messages already handled."""


class DeadLetterRow(DeadLetterMixin, Base):
    """Messages that could not be handled."""


MESSAGE_TABLES = Tables(OutboxRow, InboxRow, DeadLetterRow)


class Payment(Base):
    __tablename__ = "payments"
    __table_args__ = (
        # A booking is charged at most once, whatever messages arrive.
        UniqueConstraint("booking_id", name="uq_payments_booking"),
        CheckConstraint("amount_cents >= 0", name="ck_payments_amount"),
        CheckConstraint(
            "status IN ('AUTHORIZED', 'DECLINED', 'REFUNDED')", name="ck_payments_status"
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    booking_id: Mapped[UUID]
    amount_cents: Mapped[int]
    status: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
