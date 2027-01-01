from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, Request
from fastapi.responses import StreamingResponse
from seatsnap_common.errors import ErrorResponse

from app.api.live import MEDIA_TYPE, STREAM_HEADERS, booking_stream
from app.api.schemas import (
    BookingCreated,
    BookingIn,
    BookingOut,
    PaymentIn,
    PaymentRequested,
)
from app.db.models import BookingStatus
from app.domain import bookings, purchase

router = APIRouter(prefix="/bookings", tags=["bookings"])

# A placeholder for the login: from week 4 the user comes from the token.
UserId = Annotated[UUID, Header(alias="X-User-Id")]
IdempotencyKey = Annotated[UUID, Header(alias="Idempotency-Key")]


@router.post(
    "",
    status_code=201,
    responses={code: {"model": ErrorResponse} for code in (404, 409, 422, 503)},
)
async def create_booking(
    body: BookingIn,
    user_id: UserId,
    idempotency_key: IdempotencyKey,
    request: Request,
) -> BookingCreated:
    """Reserve seats for 5 minutes. Retry with the same Idempotency-Key after a 503."""
    state = request.app.state
    booking = await bookings.create_booking(
        state.sessions, state.inventory, user_id, idempotency_key, body.event_id, body.seat_ids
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
    return BookingOut.from_booking(booking)


@router.get(
    "/{booking_id}/stream",
    response_class=StreamingResponse,
    responses={
        200: {"content": {MEDIA_TYPE: {"schema": {"type": "string"}}}},
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
)
async def stream_booking(booking_id: UUID, user_id: UserId, request: Request) -> StreamingResponse:
    """The booking now, and again after every change, as server-sent events named "booking".

    The data is the same as in GET /bookings/{booking_id}. The stream ends after CONFIRMED or
    CANCELLED. After any other end, connect again.
    """
    state = request.app.state
    # Before the stream starts, so that a wrong id still gets a normal 404.
    async with state.sessions() as session:
        await bookings.get_booking(session, booking_id, user_id)
    events = booking_stream(state.sessions, state.changes, booking_id, user_id)
    return StreamingResponse(events, headers=STREAM_HEADERS, media_type=MEDIA_TYPE)


@router.post(
    "/{booking_id}/pay",
    status_code=202,
    responses={code: {"model": ErrorResponse} for code in (404, 409, 422)},
)
async def pay(
    booking_id: UUID,
    body: PaymentIn,
    user_id: UserId,
    idempotency_key: IdempotencyKey,
    request: Request,
) -> PaymentRequested:
    """Start the payment. Follow the booking to see the result: only CONFIRMED is a success."""
    async with request.app.state.sessions.begin() as session:
        await purchase.pay(session, booking_id, user_id, idempotency_key, body.card_last4)
    return PaymentRequested(booking_id=booking_id)
