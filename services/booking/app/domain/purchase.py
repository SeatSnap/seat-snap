"""Runs the saga: applies the decisions of saga.py to the booking and sends the commands."""

import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from seatsnap_common.errors import ApiError
from seatsnap_common.messaging.inbox import Handler
from seatsnap_common.messaging.outbox import add_message
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Booking, BookingStatus, OutboxRow
from app.domain.changes import announce
from app.domain.saga import PAY, Step, StepStatus, decide

logger = logging.getLogger(__name__)

# The answers of the other services.
TOPICS = ["evt.payments", "evt.inventory", "evt.tickets"]
MESSAGE_TYPES = [
    "payment.authorized",
    "payment.declined",
    "payment.refunded",
    "seats.confirmed",
    "seats.confirm_failed",
    "seats.released",
    "hold.expired",
    "ticket.issued",
    "ticket.failed",
]


async def pay(
    session: AsyncSession, booking_id: UUID, user_id: UUID, payment_key: UUID, card_last4: str
) -> None:
    """Start the payment. The result arrives later, as a message."""
    booking = await _lock(session, booking_id)
    if booking is None or booking.user_id != user_id:
        raise ApiError(404, "not_found", "This booking does not exist.")

    if booking.payment_key == payment_key:
        if booking.card_last4 != card_last4:
            raise ApiError(
                409,
                "idempotency_key_reused",
                "This Idempotency-Key was already used with another card.",
            )
        return  # The same request again, the payment is already running.

    never_paid = booking.payment_key is None
    now = (await session.execute(select(func.now()))).scalar_one()
    is_expired = booking.hold_expires_at is not None and booking.hold_expires_at <= now
    if never_paid and (is_expired or booking.status == BookingStatus.CANCELLED):
        raise ApiError(409, "hold_expired", "Your seats were held for 5 minutes, this time is up.")

    if not await _advance(session, booking, PAY, card_last4=card_last4):
        raise ApiError(
            409,
            "invalid_state",
            f"A booking that is {booking.status} can not be paid.",
            {"status": booking.status},
        )
    booking.payment_key = payment_key
    booking.card_last4 = card_last4


def handlers() -> dict[str, Handler]:
    return {type: _handler(type) for type in MESSAGE_TYPES}


def _handler(type: str) -> Handler:
    async def handle(session: AsyncSession, payload: dict[str, Any]) -> None:
        booking = await _lock(session, UUID(payload["booking_id"]))
        if booking is None:
            logger.warning("%s for the unknown booking %s", type, payload["booking_id"])
        elif not await _advance(session, booking, type):
            logger.info("%s ignored, booking %s is %s", type, booking.id, booking.status)

    return handle


async def _lock(session: AsyncSession, booking_id: UUID) -> Booking | None:
    """Load the booking and lock it, so its messages and requests are handled one at a time."""
    booking: Booking | None = await session.scalar(
        select(Booking).where(Booking.id == booking_id).with_for_update()
    )
    return booking


async def _advance(session: AsyncSession, booking: Booking, input: str, **details: str) -> bool:
    """Move the booking to its next state. Returns False if this input changes nothing."""
    finished = {step for step, entry in booking.steps.items() if entry["status"] == StepStatus.DONE}
    decision = decide(
        BookingStatus(booking.status),
        input,
        waiting_for=frozenset(booking.waiting_for),
        finished=frozenset(Step(step) for step in finished),
    )
    if decision is None:
        return False

    booking.status = decision.status
    booking.waiting_for = sorted(decision.waiting_for)
    booking.steps = {**booking.steps, **step_entries(decision.steps)}
    for command in decision.commands:
        service = command.split(".")[0]
        payload = {"booking_id": booking.id, **_details(booking, command), **details}
        add_message(session, OutboxRow, f"cmd.{service}", command, key=booking.id, payload=payload)
    await announce(session, booking.id)
    return True


def step_entries(steps: dict[Step, StepStatus]) -> dict[str, dict[str, str]]:
    at = datetime.now(UTC).isoformat()
    return {step: {"status": status, "at": at} for step, status in steps.items()}


def _details(booking: Booking, command: str) -> dict[str, Any]:
    """The rest of the payload, see docs/design/contracts.md section 5."""
    match command:
        case "payments.authorize":
            return {"amount_cents": booking.amount_cents}
        case "inventory.confirm" | "inventory.release":
            return {"hold_id": booking.hold_id}
        case "tickets.issue":
            return {
                "event_id": booking.event_id,
                "user_id": booking.user_id,
                "seat_ids": booking.seat_ids,
            }
        case _:
            return {}
