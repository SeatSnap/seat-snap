from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator

from app.db.models import SeatStatus

# Letters, digits, spaces and dashes, e.g. "A", "Balcony 2".
Label = Annotated[str, Field(min_length=1, max_length=20, pattern=r"^[A-Za-z0-9 \-]+$")]


class SeatIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seat_id: UUID
    section: Label = Field(examples=["A"])
    row: Label = Field(examples=["3"])
    number: int = Field(ge=1, le=10_000, examples=[12])
    price_cents: int = Field(ge=1, le=10_000_000, examples=[15000])


class EventSeatsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    on_sale_at: AwareDatetime = Field(examples=["2027-01-08T18:00:00Z"])
    seats: list[SeatIn] = Field(min_length=1, max_length=5_000)

    @field_validator("on_sale_at", mode="before")
    @classmethod
    def only_text_dates(cls, value: object) -> object:
        # Pydantic would also accept a number and read it as a Unix timestamp.
        if not isinstance(value, str):
            raise ValueError("use an ISO-8601 date with a time zone")  # noqa: TRY004
        return value

    @field_validator("on_sale_at")
    @classmethod
    def to_utc(cls, value: datetime) -> datetime:
        try:
            return value.astimezone(UTC)
        except OverflowError as exc:
            raise ValueError("date is out of range") from exc


class SeatOut(BaseModel):
    seat_id: UUID
    section: str
    row: str
    number: int
    price_cents: int
    status: SeatStatus
    version: int


class EventSeatsOut(BaseModel):
    event_id: UUID
    on_sale_at: datetime
    seats: list[SeatOut]
