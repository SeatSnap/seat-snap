from datetime import datetime
from enum import StrEnum
from uuid import UUID

from seatsnap_common.messaging.inbox import DeadLetterMixin, InboxMixin, Tables
from seatsnap_common.messaging.outbox import OutboxMixin
from sqlalchemy import (
    ARRAY,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class SeatStatus(StrEnum):
    AVAILABLE = "AVAILABLE"
    HELD = "HELD"
    SOLD = "SOLD"


class HoldStatus(StrEnum):
    ACTIVE = "ACTIVE"
    CONFIRMED = "CONFIRMED"
    RELEASED = "RELEASED"
    EXPIRED = "EXPIRED"


class Base(DeclarativeBase):
    pass


class OutboxRow(OutboxMixin, Base):
    """Messages that still have to be sent to Kafka, and the ones already sent."""


class InboxRow(InboxMixin, Base):
    """Messages already handled."""


class DeadLetterRow(DeadLetterMixin, Base):
    """Messages that could not be handled."""


MESSAGE_TABLES = Tables(OutboxRow, InboxRow, DeadLetterRow)


class EventSale(Base):
    """What inventory needs to know about an event: when its sale starts."""

    __tablename__ = "event_sales"

    event_id: Mapped[UUID] = mapped_column(primary_key=True)
    on_sale_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Hold(Base):
    """Seats reserved for one booking until expires_at."""

    __tablename__ = "holds"
    __table_args__ = (
        CheckConstraint(
            "status IN ('ACTIVE', 'CONFIRMED', 'RELEASED', 'EXPIRED')", name="ck_holds_status"
        ),
        # Only active holds can expire, so the expiry job needs only those.
        Index("ix_holds_active_expiry", "expires_at", postgresql_where=text("status = 'ACTIVE'")),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    # Unique: repeating a request for the same booking can never create a second hold.
    booking_id: Mapped[UUID] = mapped_column(unique=True)
    event_id: Mapped[UUID] = mapped_column(ForeignKey("event_sales.event_id"))
    user_id: Mapped[UUID]
    seat_ids: Mapped[list[UUID]] = mapped_column(ARRAY(Uuid))
    amount_cents: Mapped[int]
    status: Mapped[str] = mapped_column(server_default=HoldStatus.ACTIVE)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Seat(Base):
    __tablename__ = "seats"
    __table_args__ = (
        # Also serves as the index for "all seats of an event, in order".
        UniqueConstraint("event_id", "section", "row", "number", name="uq_seats_position"),
        CheckConstraint("status IN ('AVAILABLE', 'HELD', 'SOLD')", name="ck_seats_status"),
        CheckConstraint("price_cents > 0", name="ck_seats_price"),
        # A seat belongs to a hold exactly while it is HELD or SOLD.
        CheckConstraint("(status = 'AVAILABLE') = (hold_id IS NULL)", name="ck_seats_hold"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    event_id: Mapped[UUID] = mapped_column(ForeignKey("event_sales.event_id"))
    section: Mapped[str]
    row: Mapped[str]
    number: Mapped[int]
    price_cents: Mapped[int]
    status: Mapped[str] = mapped_column(server_default=SeatStatus.AVAILABLE)
    # Goes up by 1 at every status change, so consumers can ignore older messages.
    version: Mapped[int] = mapped_column(server_default="1")
    hold_id: Mapped[UUID | None] = mapped_column(ForeignKey("holds.id"), index=True)
