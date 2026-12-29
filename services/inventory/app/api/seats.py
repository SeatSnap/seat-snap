from collections.abc import AsyncIterator
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.errors import ApiError, ErrorResponse
from app.api.schemas import EventSeatsIn, EventSeatsOut, SeatOut
from app.db import seats as seats_db
from app.db.models import SeatStatus

router = APIRouter(tags=["seats"])


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.sessions() as session:
        yield session


Session = Annotated[AsyncSession, Depends(get_session)]


@router.get(
    "/events/{event_id}/seats",
    responses={404: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
)
async def get_event_seats(event_id: UUID, session: Session) -> EventSeatsOut:
    """All seats of an event with their current status."""
    sale = await seats_db.get_event_sale(session, event_id)
    if sale is None:
        raise ApiError(404, "not_found", "This event does not exist.")

    seats = await seats_db.list_seats(session, event_id)
    return EventSeatsOut(
        event_id=event_id,
        on_sale_at=sale.on_sale_at,
        seats=[
            SeatOut(
                seat_id=seat.id,
                section=seat.section,
                row=seat.row,
                number=seat.number,
                price_cents=seat.price_cents,
                status=SeatStatus(seat.status),
                version=seat.version,
            )
            for seat in seats
        ],
    )


@router.put(
    "/admin/events/{event_id}/seats",
    status_code=204,
    responses={409: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
)
async def put_event_seats(event_id: UUID, body: EventSeatsIn, session: Session) -> None:
    """Set the sale start and add missing seats. Internal: used by the seed, safe to repeat."""
    rows = [
        {
            "id": seat.seat_id,
            "section": seat.section,
            "row": seat.row,
            "number": seat.number,
            "price_cents": seat.price_cents,
        }
        for seat in body.seats
    ]
    async with session.begin():
        await seats_db.upsert_event_sale(session, event_id, body.on_sale_at)
        if not await seats_db.add_missing_seats(session, event_id, rows):
            # Raising inside the transaction rolls everything back.
            raise ApiError(
                409, "seat_conflict", "A seat id or position is already used by another seat."
            )
