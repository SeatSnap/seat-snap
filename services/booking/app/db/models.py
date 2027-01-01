from datetime import datetime
from enum import StrEnum
from uuid import UUID

from seatsnap_common.messaging.outbox import OutboxMixin
from sqlalchemy import ARRAY, CheckConstraint, DateTime, UniqueConstraint, Uuid, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class BookingStatus(StrEnum):
    """The steps of a booking, see docs/design/contracts.md section 6."""

    PENDING = "PENDING"
    SEATS_HELD = "SEATS_HELD"
    PAYMENT_REQUESTED = "PAYMENT_REQUESTED"
    PAID = "PAID"
    SEATS_CONFIRMED = "SEATS_CONFIRMED"
    CONFIRMED = "CONFIRMED"
    COMPENSATING = "COMPENSATING"
    CANCELLED = "CANCELLED"


class Base(DeclarativeBase):
    pass


class OutboxRow(OutboxMixin, Base):
    """Messages that still have to be sent to Kafka, and the ones already sent."""


class Booking(Base):
    __tablename__ = "bookings"
    __table_args__ = (
        # A user who clicks twice, or whose browser retries, still gets one booking.
        UniqueConstraint("user_id", "idempotency_key", name="uq_bookings_idempotency_key"),
        CheckConstraint(
            "status IN ('PENDING', 'SEATS_HELD', 'PAYMENT_REQUESTED', 'PAID',"
            " 'SEATS_CONFIRMED', 'CONFIRMED', 'COMPENSATING', 'CANCELLED')",
            name="ck_bookings_status",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    idempotency_key: Mapped[UUID]
    event_id: Mapped[UUID]
    seat_ids: Mapped[list[UUID]] = mapped_column(ARRAY(Uuid))
    status: Mapped[str] = mapped_column(server_default=BookingStatus.PENDING)
    # Empty until inventory has held the seats.
    hold_id: Mapped[UUID | None]
    hold_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    amount_cents: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
