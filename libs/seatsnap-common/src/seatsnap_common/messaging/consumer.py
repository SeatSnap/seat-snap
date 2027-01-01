import asyncio
import logging
from contextlib import suppress

from aiokafka import AIOKafkaConsumer, TopicPartition

from seatsnap_common.messaging.inbox import Inbox

logger = logging.getLogger(__name__)

FIRST_RETRY_SECONDS = 0.5
MAX_RETRY_SECONDS = 10.0


class KafkaConsumer:
    """Reads messages from Kafka and gives them, one by one, to the inbox."""

    def __init__(self, bootstrap_servers: str, group: str, topics: list[str], inbox: Inbox) -> None:
        """group: the service name. Its replicas share the work, each message goes to one."""
        self._bootstrap_servers = bootstrap_servers
        self._group = group
        self._topics = topics
        self._inbox = inbox
        self._retry_seconds = FIRST_RETRY_SECONDS

    async def run(self) -> None:
        """Receive messages until the task is cancelled."""
        while True:
            try:
                await self._receive_messages()
            except Exception as exc:  # noqa: BLE001, the consumer must survive any error
                # Nothing is lost: we continue after the last message we told Kafka about.
                logger.warning("consumer: %r, trying again in %.1f s", exc, self._retry_seconds)
                await asyncio.sleep(self._retry_seconds)
                self._retry_seconds = min(self._retry_seconds * 2, MAX_RETRY_SECONDS)

    async def _receive_messages(self) -> None:
        kafka = AIOKafkaConsumer(
            *self._topics,
            bootstrap_servers=self._bootstrap_servers,
            group_id=self._group,
            # Kafka must remember a message as done only after we saved its result.
            enable_auto_commit=False,
            # A new service also gets the messages from before its first start.
            auto_offset_reset="earliest",
        )
        try:
            await kafka.start()
            async for record in kafka:
                key = (record.key or b"").decode(errors="replace")
                await self._inbox.receive(record.topic, key, record.value or b"")
                partition = TopicPartition(record.topic, record.partition)
                await kafka.commit({partition: record.offset + 1})
                self._retry_seconds = FIRST_RETRY_SECONDS
        finally:
            with suppress(Exception):
                await asyncio.wait_for(kafka.stop(), timeout=5)
