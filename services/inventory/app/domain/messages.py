"""What inventory tells the other services. Everything goes to evt.inventory."""

from collections.abc import Sequence
from uuid import UUID

from seatsnap_common.messaging.outbox import add_message
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import OutboxRow, Seat

TOPIC = "evt.inventory"


def seats_changed(session: AsyncSession, type: str, seats: Sequence[Seat], **details: str) -> None:
    """One message per seat, for the seat map: seat.held, seat.sold or seat.released."""
    for seat in seats:
        payload = {
            "event_id": seat.event_id,
            "seat_id": seat.id,
            "version": seat.version,
            **details,
        }
        add_message(session, OutboxRow, TOPIC, type, key=seat.id, payload=payload)


def hold_changed(
    session: AsyncSession, type: str, booking_id: UUID, hold_id: UUID, **details: str
) -> None:
    """One message per booking, for the saga: seats.confirmed, hold.expired and so on."""
    payload = {"booking_id": booking_id, "hold_id": hold_id, **details}
    add_message(session, OutboxRow, TOPIC, type, key=booking_id, payload=payload)
