import asyncio
import json
import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from aiokafka import AIOKafkaProducer
from fastapi.encoders import jsonable_encoder
from seatsnap_common.correlation import correlation_id

logger = logging.getLogger(__name__)


def build_message(type: str, aggregate_id: UUID, payload: dict[str, Any]) -> dict[str, Any]:
    """The envelope every SeatSnap message has, see docs/design/contracts.md section 5."""
    message = {
        "message_id": uuid4(),
        "type": type,
        "occurred_at": datetime.now(UTC),
        "aggregate_id": aggregate_id,
        "correlation_id": correlation_id.get(),
        "payload": payload,
    }
    encoded: dict[str, Any] = jsonable_encoder(message)
    return encoded


class MessagePublisher:
    """Sends messages straight to Kafka.

    If Kafka is down the message is lost: we only log it, because the booking itself is fine.
    In week 2 the outbox replaces this, so that messages can not get lost.
    """

    def __init__(self, bootstrap_servers: str) -> None:
        self._bootstrap_servers = bootstrap_servers
        self._producer: AIOKafkaProducer | None = None
        self._starting = asyncio.Lock()

    async def publish(
        self, topic: str, type: str, aggregate_id: UUID, payload: dict[str, Any]
    ) -> None:
        message = build_message(type, aggregate_id, payload)
        try:
            producer = await self._connected_producer()
            await producer.send_and_wait(
                topic, key=str(aggregate_id).encode(), value=json.dumps(message).encode()
            )
        except Exception:
            logger.exception("could not publish %s for %s", type, aggregate_id)

    async def close(self) -> None:
        if self._producer is not None:
            await self._producer.stop()

    async def _connected_producer(self) -> AIOKafkaProducer:
        """Connect at the first message, so the service also starts when Kafka is down."""
        async with self._starting:
            if self._producer is None:
                producer = AIOKafkaProducer(
                    bootstrap_servers=self._bootstrap_servers, enable_idempotence=True
                )
                try:
                    await producer.start()
                except BaseException:
                    await producer.stop()
                    raise
                self._producer = producer
            return self._producer
