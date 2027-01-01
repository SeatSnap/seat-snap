from datetime import datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.db.models import Booking, BookingStatus
from app.domain.saga import Step, StepStatus


class BookingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: UUID
    seat_ids: list[UUID] = Field(
        min_length=1, max_length=10, json_schema_extra={"uniqueItems": True}
    )

    @field_validator("seat_ids")
    @classmethod
    def seat_ids_are_unique(cls, seat_ids: list[UUID]) -> list[UUID]:
        if len(set(seat_ids)) != len(seat_ids):
            raise ValueError("seat_ids must be unique")
        return seat_ids


class BookingCreated(BaseModel):
    booking_id: UUID
    status: BookingStatus
    hold_expires_at: datetime | None
    amount_cents: int | None


class PaymentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Never a full card number (decision D7).
    card_last4: str = Field(min_length=4, max_length=4, pattern="^[0-9]{4}$")


class PaymentRequested(BaseModel):
    booking_id: UUID
    status: Literal[BookingStatus.PAYMENT_REQUESTED] = BookingStatus.PAYMENT_REQUESTED


class StepOut(BaseModel):
    step: Step
    status: StepStatus = StepStatus.PENDING
    at: datetime | None = None


class BookingOut(BookingCreated):
    event_id: UUID
    seat_ids: list[UUID]
    created_at: datetime
    updated_at: datetime
    steps: list[StepOut]

    @classmethod
    def from_booking(cls, booking: Booking) -> Self:
        return cls(
            booking_id=booking.id,
            event_id=booking.event_id,
            seat_ids=booking.seat_ids,
            amount_cents=booking.amount_cents,
            status=BookingStatus(booking.status),
            hold_expires_at=booking.hold_expires_at,
            created_at=booking.created_at,
            updated_at=booking.updated_at,
            steps=[StepOut(step=step, **booking.steps.get(step, {})) for step in Step],
        )
