"""The inbox: every message is handled once, even if Kafka delivers it twice.

The handler's changes and the message_id are saved in the same transaction. If the same message
arrives again, its id is already in the "inbox" table and the message is skipped. If the handler
fails, both are undone and the message can be tried again.

A message that keeps failing must not block the ones behind it. After a few attempts it is
"dead-lettered": saved in the "dlq_messages" table and sent to the topic "<topic>.dlq". Somebody
can then look at it, fix the cause and send it again, see dlq.py.
"""

import asyncio
import json
import logging
import random
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, DateTime, Identity, func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import Mapped, mapped_column

from seatsnap_common.correlation import correlation_id
from seatsnap_common.messaging.outbox import OutboxMixin, add_row

logger = logging.getLogger(__name__)

ATTEMPTS = 5
FIRST_WAIT_SECONDS = 0.2
MAX_WAIT_SECONDS = 5.0

# Gets the payload of a message. Its changes must go through the given session.
Handler = Callable[[AsyncSession, dict[str, Any]], Awaitable[None]]


class InboxMixin:
    """The ids of the messages this service has handled."""

    __tablename__ = "inbox"

    message_id: Mapped[UUID] = mapped_column(primary_key=True)
    topic: Mapped[str]
    processed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class DeadLetterMixin:
    """Messages this service could not handle."""

    __tablename__ = "dlq_messages"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    topic: Mapped[str]
    key: Mapped[str]
    # Exactly what arrived, as text, because it may not even be valid JSON.
    value: Mapped[str]
    error: Mapped[str]
    failed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Set when somebody sends the message again.
    redriven_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


@dataclass(frozen=True)
class Tables:
    outbox: type[OutboxMixin]
    inbox: type[InboxMixin]
    dead_letters: type[DeadLetterMixin]


class Inbox:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        tables: Tables,
        handlers: Mapping[str, Handler],
    ) -> None:
        """handlers: message type -> function. Messages of any other type are ignored."""
        self._sessions = sessions
        self._tables = tables
        self._handlers = handlers

    async def receive(self, topic: str, key: str, value: bytes) -> None:
        """Handle one message. When this returns, the message is done: handled, skipped or
        dead-lettered. It raises only if the result could not be saved, then try it again later.
        """
        try:
            message = json.loads(value)
            message_id = UUID(message["message_id"])
            handler = self._handlers.get(message["type"])
            payload = message["payload"]
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            # It will not get better by trying again.
            await self._dead_letter(topic, key, value, exc)
            return
        if handler is None:
            return

        # Messages sent by the handler belong to the same user request.
        token = correlation_id.set(message.get("correlation_id") or str(uuid4()))
        try:
            for attempt in range(1, ATTEMPTS + 1):
                try:
                    await self._handle_once(topic, message_id, handler, payload)
                    return
                except Exception as exc:  # noqa: BLE001, a handler can fail in any way
                    logger.warning(
                        "%s %s failed, attempt %d: %r", message["type"], message_id, attempt, exc
                    )
                    if attempt == ATTEMPTS:
                        await self._dead_letter(topic, key, value, exc)
                    else:
                        await asyncio.sleep(_wait_seconds(attempt))
        finally:
            correlation_id.reset(token)

    async def _handle_once(
        self, topic: str, message_id: UUID, handler: Handler, payload: dict[str, Any]
    ) -> None:
        inbox = self._tables.inbox
        async with self._sessions.begin() as session:
            is_new = await session.scalar(
                insert(inbox)
                .values(message_id=message_id, topic=topic)
                .on_conflict_do_nothing()
                .returning(inbox.message_id)
            )
            if is_new is None:
                logger.info("message %s was already handled, skipping it", message_id)
                return
            await handler(session, payload)

    async def _dead_letter(self, topic: str, key: str, value: bytes, exc: Exception) -> None:
        # PostgreSQL can not store the character NUL in a text.
        text = value.decode(errors="replace").replace("\x00", "\ufffd")
        error = repr(exc).replace("\x00", "\ufffd")[:1000]
        async with self._sessions.begin() as session:
            row = self._tables.dead_letters()
            row.topic, row.key, row.value, row.error = topic, key, text, error
            session.add(row)
            add_row(
                session,
                self._tables.outbox,
                f"{topic}.dlq",
                key,
                {"topic": topic, "error": error, "value": text},
            )
        logger.error("message on %s moved to the dead letters: %s", topic, error)


def _wait_seconds(attempt: int) -> float:
    """Longer after every attempt, and random, so that replicas do not all retry together."""
    longest: float = min(FIRST_WAIT_SECONDS * 2**attempt, MAX_WAIT_SECONDS)
    return random.uniform(longest / 2, longest)
