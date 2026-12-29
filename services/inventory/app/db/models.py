from datetime import datetime
from enum import StrEnum
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class SeatStatus(StrEnum):
    AVAILABLE = "AVAILABLE"
    HELD = "HELD"
    SOLD = "SOLD"


class Base(DeclarativeBase):
    pass


class EventSale(Base):
    """What inventory needs to know about an event: when its sale starts."""

    __tablename__ = "event_sales"

    event_id: Mapped[UUID] = mapped_column(primary_key=True)
    on_sale_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Seat(Base):
    __tablename__ = "seats"
    __table_args__ = (
        # Also serves as the index for "all seats of an event, in order".
        UniqueConstraint("event_id", "section", "row", "number", name="uq_seats_position"),
        CheckConstraint("status IN ('AVAILABLE', 'HELD', 'SOLD')", name="ck_seats_status"),
        CheckConstraint("price_cents > 0", name="ck_seats_price"),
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
