from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.db.models import BookingStatus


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


class BookingOut(BookingCreated):
    event_id: UUID
    seat_ids: list[UUID]
    created_at: datetime
    updated_at: datetime
