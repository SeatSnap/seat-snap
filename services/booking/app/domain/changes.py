"""Tells open live streams that a booking has changed.

There can be several replicas of this service: one handles a message while another one holds the
user's stream. So the news goes through PostgreSQL (NOTIFY / LISTEN). NOTIFY is part of the
transaction that changes the booking: it is sent if, and only if, the change was saved.
"""

import asyncio
import logging
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

import psycopg
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

CHANNEL = "booking_changed"
RETRY_SECONDS = 2


async def announce(session: AsyncSession, booking_id: UUID) -> None:
    await session.execute(select(func.pg_notify(CHANNEL, str(booking_id))))


class BookingChanges:
    """One database connection per replica listens for all its streams."""

    def __init__(self, database_url: str) -> None:
        """database_url: a plain PostgreSQL address, without the "+psycopg" of SQLAlchemy."""
        self._database_url = database_url
        self._waiting: dict[str, set[asyncio.Event]] = defaultdict(set)

    @contextmanager
    def watch(self, booking_id: UUID) -> Iterator[asyncio.Event]:
        """The event is set each time this booking changes."""
        key, event = str(booking_id), asyncio.Event()
        self._waiting[key].add(event)
        try:
            yield event
        finally:
            self._waiting[key].discard(event)
            if not self._waiting[key]:
                del self._waiting[key]

    async def run(self) -> None:
        """Listen until the task is cancelled."""
        while True:
            try:
                await self._listen()
            except psycopg.Error as exc:
                logger.warning("live updates: %r, trying again in %d s", exc, RETRY_SECONDS)
            await asyncio.sleep(RETRY_SECONDS)

    async def _listen(self) -> None:
        connection = await psycopg.AsyncConnection.connect(self._database_url, autocommit=True)
        async with connection:
            await connection.execute(f"LISTEN {CHANNEL}")
            # Something may have changed while nobody was listening, so let every stream look.
            for events in self._waiting.values():
                _set_all(events)
            async for change in connection.notifies():
                _set_all(self._waiting.get(change.payload, set()))


def _set_all(events: set[asyncio.Event]) -> None:
    for event in events:
        event.set()
