from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Header, Request
from seatsnap_common.errors import ErrorResponse

from app.api.schemas import BookingCreated, BookingIn, BookingOut
from app.db.models import Booking, BookingStatus
from app.domain import bookings

router = APIRouter(prefix="/bookings", tags=["bookings"])

# A placeholder for the login: from week 4 the user comes from the token.
UserId = Annotated[UUID, Header(alias="X-User-Id")]


@router.post(
    "",
    status_code=201,
    responses={code: {"model": ErrorResponse} for code in (404, 409, 422, 503)},
)
async def create_booking(
    body: BookingIn,
    user_id: UserId,
    idempotency_key: Annotated[UUID, Header(alias="Idempotency-Key")],
    request: Request,
    background: BackgroundTasks,
) -> BookingCreated:
    """Reserve seats for 5 minutes. Retry with the same Idempotency-Key after a 503."""
    state = request.app.state
    booking, is_new = await bookings.create_booking(
        state.sessions, state.inventory, user_id, idempotency_key, body.event_id, body.seat_ids
    )
    if is_new:
        # Runs after the response is sent, so a slow Kafka does not make the user wait.
        background.add_task(
            state.publisher.publish,
            "evt.booking",
            "booking.created",
            booking.id,
            _created_payload(booking),
        )
    return BookingCreated(
        booking_id=booking.id,
        status=BookingStatus(booking.status),
        hold_expires_at=booking.hold_expires_at,
        amount_cents=booking.amount_cents,
    )


@router.get("/{booking_id}", responses={code: {"model": ErrorResponse} for code in (404, 422)})
async def get_booking(booking_id: UUID, user_id: UserId, request: Request) -> BookingOut:
    """One of the user's own bookings."""
    async with request.app.state.sessions() as session:
        booking = await bookings.get_booking(session, booking_id, user_id)
    return BookingOut(
        booking_id=booking.id,
        event_id=booking.event_id,
        seat_ids=booking.seat_ids,
        amount_cents=booking.amount_cents,
        status=BookingStatus(booking.status),
        hold_expires_at=booking.hold_expires_at,
        created_at=booking.created_at,
        updated_at=booking.updated_at,
    )


def _created_payload(booking: Booking) -> dict[str, object]:
    return {
        "booking_id": booking.id,
        "event_id": booking.event_id,
        "user_id": booking.user_id,
        "seat_ids": booking.seat_ids,
        "amount_cents": booking.amount_cents,
        "hold_expires_at": booking.hold_expires_at,
    }
