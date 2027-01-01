import asyncio
import json
from collections.abc import Sequence
from contextlib import suppress
from typing import Any, Protocol

from aiokafka import AIOKafkaProducer


class OutgoingMessage(Protocol):
    topic: str
    key: str
    message: dict[str, Any]


class Producer(Protocol):
    """What the outbox relay needs. Tests use a fake one."""

    async def connect(self) -> None: ...

    async def send(self, messages: Sequence[OutgoingMessage]) -> None:
        """Returns when Kafka has stored all messages, raises if it has not."""

    async def close(self) -> None: ...


class KafkaProducer:
    def __init__(self, bootstrap_servers: str) -> None:
        self._bootstrap_servers = bootstrap_servers
        self._kafka: AIOKafkaProducer | None = None

    async def connect(self) -> None:
        if self._kafka is not None:
            return
        # Idempotence implies acks=all: a message counts as sent once all replicas have it.
        kafka = AIOKafkaProducer(
            bootstrap_servers=self._bootstrap_servers,
            enable_idempotence=True,
            request_timeout_ms=5_000,
        )
        try:
            await kafka.start()
        except BaseException:
            await kafka.stop()
            raise
        self._kafka = kafka

    async def send(self, messages: Sequence[OutgoingMessage]) -> None:
        assert self._kafka is not None, "call connect() first"
        try:
            # send() only queues a message. Its result arrives later, so queue all, then wait.
            results = [
                await self._kafka.send(
                    message.topic,
                    key=message.key.encode(),
                    value=json.dumps(message.message).encode(),
                )
                for message in messages
            ]
            await asyncio.gather(*results)
        except Exception:
            # Start the next attempt with a new connection instead of a half broken one.
            await self.close()
            raise

    async def close(self) -> None:
        if self._kafka is None:
            return
        kafka, self._kafka = self._kafka, None
        with suppress(Exception):
            # stop() first tries to send what is queued, which can not work if Kafka is down.
            await asyncio.wait_for(kafka.stop(), timeout=5)
