from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from seatsnap_common.errors import ApiError
from seatsnap_common.http import ServiceClient, ServiceError, ServiceUnavailableError
from seatsnap_common.messaging.outbox import add_message
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models import Booking, BookingStatus, OutboxRow
from app.domain.purchase import step_entries
from app.domain.saga import Step, StepStatus

Sessions = async_sessionmaker[AsyncSession]


async def create_booking(
    sessions: Sessions,
    inventory: ServiceClient,
    user_id: UUID,
    idempotency_key: UUID,
    event_id: UUID,
    seat_ids: list[UUID],
) -> Booking:
    """Create a booking and hold its seats in inventory. A repeated request returns the same one.

    There is no open transaction while we wait for inventory. So we first save the booking as
    PENDING, then ask for the seats, then save the answer. If inventory did hold the seats but
    its answer got lost, a retry finds the PENDING booking and asks again with the same
    booking id, and inventory returns the hold it already made.
    """
    booking = await _save_pending(sessions, user_id, idempotency_key, event_id, seat_ids)
    if booking.status != BookingStatus.PENDING:
        return booking

    try:
        hold = await inventory.request("POST", "/holds", json=_hold_request(booking))
    except ServiceUnavailableError as exc:
        raise _inventory_unavailable() from exc
    except ServiceError as exc:
        # Inventory said no, so there is nothing to keep.
        await _delete_pending(sessions, booking.id)
        if exc.status in (404, 409):
            raise ApiError(exc.status, exc.error, exc.message, exc.details) from exc
        raise _inventory_unavailable() from exc

    return await _save_hold(sessions, booking.id, hold)


async def get_booking(session: AsyncSession, booking_id: UUID, user_id: UUID) -> Booking:
    booking = await session.get(Booking, booking_id)
    # Somebody else's booking looks the same as a missing one, so ids can not be probed.
    if booking is None or booking.user_id != user_id:
        raise ApiError(404, "not_found", "This booking does not exist.")
    return booking


async def _save_pending(
    sessions: Sessions,
    user_id: UUID,
    idempotency_key: UUID,
    event_id: UUID,
    seat_ids: list[UUID],
) -> Booking:
    """Save a new booking, or return the one that this key already created."""
    async with sessions.begin() as session:
        new_booking = (
            insert(Booking)
            .values(
                id=uuid4(),
                user_id=user_id,
                idempotency_key=idempotency_key,
                event_id=event_id,
                seat_ids=seat_ids,
            )
            .on_conflict_do_nothing(constraint="uq_bookings_idempotency_key")
            .returning(Booking)
        )
        booking = await session.scalar(new_booking)
        if booking is not None:
            return booking

        booking = await session.scalar(
            select(Booking).where(
                Booking.user_id == user_id, Booking.idempotency_key == idempotency_key
            )
        )
        if booking is None:
            # A parallel request with the same key was rejected and deleted it just now.
            raise _inventory_unavailable()
        if booking.event_id != event_id or set(booking.seat_ids) != set(seat_ids):
            raise ApiError(
                422,
                "idempotency_key_reused",
                "This Idempotency-Key was already used for another booking.",
            )
        return booking


async def _save_hold(sessions: Sessions, booking_id: UUID, hold: dict[str, Any]) -> Booking:
    """Save the answer of inventory and announce the booking, in one transaction."""
    async with sessions.begin() as session:
        updated: Booking | None = await session.scalar(
            update(Booking)
            # Two parallel requests with the same key get the same hold. Only one saves it.
            .where(Booking.id == booking_id, Booking.status == BookingStatus.PENDING)
            .values(
                status=BookingStatus.SEATS_HELD,
                hold_id=UUID(hold["hold_id"]),
                hold_expires_at=datetime.fromisoformat(hold["expires_at"]),
                amount_cents=hold["amount_cents"],
                steps=step_entries({Step.SEATS_HELD: StepStatus.DONE}),
            )
            .returning(Booking)
        )
        if updated is not None:
            add_message(
                session,
                OutboxRow,
                "evt.booking",
                "booking.created",
                key=updated.id,
                payload={
                    "booking_id": updated.id,
                    "event_id": updated.event_id,
                    "user_id": updated.user_id,
                    "seat_ids": updated.seat_ids,
                    "amount_cents": updated.amount_cents,
                    "hold_expires_at": updated.hold_expires_at,
                },
            )
            return updated

        booking = await session.get(Booking, booking_id)
        if booking is None:
            raise _inventory_unavailable()
        return booking


async def _delete_pending(sessions: Sessions, booking_id: UUID) -> None:
    async with sessions.begin() as session:
        await session.execute(
            delete(Booking).where(Booking.id == booking_id, Booking.status == BookingStatus.PENDING)
        )


def _hold_request(booking: Booking) -> dict[str, Any]:
    return {
        "booking_id": str(booking.id),
        "event_id": str(booking.event_id),
        "user_id": str(booking.user_id),
        "seat_ids": [str(seat_id) for seat_id in booking.seat_ids],
    }


def _inventory_unavailable() -> ApiError:
    return ApiError(
        503,
        "inventory_unavailable",
        "Booking is temporarily unavailable. Please try again in a minute.",
    )
