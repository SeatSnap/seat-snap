"""The transactional outbox: a message is sent if, and only if, its change was saved.

Sending to Kafka right after a commit can go wrong: if the service stops, or Kafka is down at
that moment, the change is saved but nobody hears about it. So the service only writes the
message into its own "outbox" table, in the same transaction as the change. The relay, a
background task, then copies messages from the table to Kafka and retries until it works.

A message can be sent twice, if the service stops after sending and before marking it as sent.
That is why consumers skip a message_id they already know.
"""

import asyncio
import logging
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import BigInteger, DateTime, Identity, Index, func, select, text, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.orm.decl_api import declared_attr

from seatsnap_common.messaging.message import build_message
from seatsnap_common.messaging.producer import Producer

logger = logging.getLogger(__name__)

BATCH_SIZE = 100
POLL_SECONDS = 0.2
MAX_RETRY_SECONDS = 10.0


class OutboxMixin:
    """The outbox table. Each service adds it to its own models:

    class OutboxRow(OutboxMixin, Base): ...
    """

    __tablename__ = "outbox"

    # Increases with every message, so the relay sends them in the order they were written.
    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    topic: Mapped[str]
    key: Mapped[str]
    message: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    @declared_attr.directive
    def __table_args__(cls) -> tuple[Any, ...]:
        # Almost all rows are published, the relay only looks for the few that are not.
        return (
            Index("ix_outbox_unpublished", "id", postgresql_where=text("published_at IS NULL")),
        )


def add_message(
    session: AsyncSession,
    row_type: type[OutboxMixin],
    topic: str,
    type: str,
    key: UUID,
    payload: dict[str, Any],
) -> None:
    """Save a message together with the other changes of this session's transaction."""
    add_row(session, row_type, topic, str(key), build_message(type, key, payload))


def add_row(
    session: AsyncSession,
    row_type: type[OutboxMixin],
    topic: str,
    key: str,
    message: dict[str, Any],
) -> None:
    """Like add_message, for a message that is already complete."""
    row = row_type()
    row.topic = topic
    row.key = key
    row.message = message
    session.add(row)


class OutboxRelay:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        row_type: type[OutboxMixin],
        producer: Producer,
    ) -> None:
        self._sessions = sessions
        self._row_type = row_type
        self._producer = producer

    async def run(self) -> None:
        """Send messages until the task is cancelled."""
        retry_seconds = POLL_SECONDS
        while True:
            try:
                sent = await self.send_batch()
                retry_seconds = POLL_SECONDS
                if sent < BATCH_SIZE:
                    await asyncio.sleep(POLL_SECONDS)
            except Exception as exc:  # noqa: BLE001, the relay must survive any error
                # Nothing is lost: the messages are still in the table. Wait longer each time.
                retry_seconds = min(retry_seconds * 2, MAX_RETRY_SECONDS)
                logger.warning("outbox: %r, trying again in %.1f s", exc, retry_seconds)
                await asyncio.sleep(retry_seconds)

    async def send_batch(self) -> int:
        """Send the oldest unpublished messages and return how many there were."""
        # Connect first, so no rows are locked while Kafka is unreachable.
        await self._producer.connect()

        row_type = self._row_type
        async with self._sessions.begin() as session:
            query = (
                select(row_type)
                .where(row_type.published_at.is_(None))
                .order_by(row_type.id)
                .limit(BATCH_SIZE)
                # Another replica of this service skips the rows we are sending.
                .with_for_update(skip_locked=True)
            )
            rows = (await session.scalars(query)).all()
            if rows:
                await self._producer.send(rows)
                await session.execute(
                    update(row_type)
                    .where(row_type.id.in_([row.id for row in rows]))
                    .values(published_at=func.now())
                    .execution_options(synchronize_session=False)
                )
        return len(rows)
