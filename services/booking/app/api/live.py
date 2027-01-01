import asyncio
from collections.abc import AsyncIterator
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.schemas import BookingOut
from app.db.models import BookingStatus
from app.domain.bookings import get_booking
from app.domain.changes import BookingChanges

# Without news we look again after this time. It also keeps the connection open: proxies close
# connections that stay silent, usually after 60 seconds.
SILENCE_SECONDS = 10.0

FINAL = (BookingStatus.CONFIRMED, BookingStatus.CANCELLED)


MEDIA_TYPE = "text/event-stream"
# Proxies must pass on every event at once, and never store them.
STREAM_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


async def booking_stream(
    sessions: async_sessionmaker[AsyncSession],
    changes: BookingChanges,
    booking_id: UUID,
    user_id: UUID,
) -> AsyncIterator[str]:
    """Server-sent events: the booking as it is now, then again after every change.

    Every event holds the complete booking. So it does no harm if two quick changes arrive as one
    event, or if the browser loses the connection and comes back later.
    """
    last_sent = None
    with changes.watch(booking_id) as changed:
        while True:
            # Cleared before we look: a change that comes while we look is not missed.
            changed.clear()
            async with sessions() as session:
                booking = BookingOut.from_booking(await get_booking(session, booking_id, user_id))
            data = booking.model_dump_json()
            if data != last_sent:
                last_sent = data
                yield f"event: booking\ndata: {data}\n\n"
            else:
                yield ": still here\n\n"
            if booking.status in FINAL:
                return
            try:
                await asyncio.wait_for(changed.wait(), SILENCE_SECONDS)
            except TimeoutError:
                pass
