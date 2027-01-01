import asyncio
from collections.abc import Awaitable, Callable, Iterator, Sequence
from uuid import uuid4

import psycopg
import pytest
from seatsnap_common.messaging.outbox import OutboxRelay, add_message
from seatsnap_common.messaging.producer import OutgoingMessage
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.models import OutboxRow

Sessions = async_sessionmaker[AsyncSession]


class FakeKafka:
    def __init__(self) -> None:
        self.is_down = False
        self.received: list[int] = []

    async def connect(self) -> None:
        pass

    async def send(self, messages: Sequence[OutgoingMessage]) -> None:
        if self.is_down:
            raise ConnectionError("Kafka is down")
        self.received += [message.message["payload"]["number"] for message in messages]

    async def close(self) -> None:
        pass


@pytest.fixture
def empty_database(database_url: str) -> Iterator[str]:
    with psycopg.connect(database_url.replace("+psycopg", "")) as db:
        db.execute("TRUNCATE outbox")
    yield database_url


def run(database_url: str, test: Callable[[Sessions], Awaitable[None]]) -> None:
    async def with_sessions() -> None:
        engine = create_async_engine(database_url)
        await test(async_sessionmaker(engine, expire_on_commit=False))
        await engine.dispose()

    asyncio.run(with_sessions())


def add(session: AsyncSession, number: int) -> None:
    add_message(session, OutboxRow, "evt.booking", "test", uuid4(), {"number": number})


def test_messages_are_sent_once_and_in_order(empty_database: str) -> None:
    async def test(sessions: Sessions) -> None:
        kafka = FakeKafka()
        relay = OutboxRelay(sessions, OutboxRow, kafka)
        async with sessions.begin() as session:
            for number in range(150):  # more than one batch
                add(session, number)

        assert [await relay.send_batch() for _ in range(3)] == [100, 50, 0]
        assert kafka.received == list(range(150))

    run(empty_database, test)


def test_nothing_is_sent_when_the_change_is_rolled_back(empty_database: str) -> None:
    async def test(sessions: Sessions) -> None:
        kafka = FakeKafka()
        with pytest.raises(RuntimeError):
            async with sessions.begin() as session:
                add(session, 1)
                raise RuntimeError("the change failed")

        assert await OutboxRelay(sessions, OutboxRow, kafka).send_batch() == 0
        assert kafka.received == []

    run(empty_database, test)


def test_messages_survive_a_kafka_outage(empty_database: str) -> None:
    async def test(sessions: Sessions) -> None:
        kafka = FakeKafka()
        kafka.is_down = True
        async with sessions.begin() as session:
            add(session, 1)

        # The whole background task, not only one batch: it has to survive the error too.
        task = asyncio.create_task(OutboxRelay(sessions, OutboxRow, kafka).run())
        await asyncio.sleep(0.5)
        assert kafka.received == []
        kafka.is_down = False

        async with asyncio.timeout(5):
            while not kafka.received:
                await asyncio.sleep(0.05)
        await asyncio.sleep(0.5)
        assert kafka.received == [1]
        task.cancel()

    run(empty_database, test)


def test_two_replicas_do_not_send_the_same_message(empty_database: str) -> None:
    async def test(sessions: Sessions) -> None:
        kafka = FakeKafka()
        async with sessions.begin() as session:
            for number in range(200):
                add(session, number)

        replicas = [OutboxRelay(sessions, OutboxRow, kafka) for _ in range(2)]
        await asyncio.gather(*(relay.send_batch() for relay in replicas))

        assert sorted(kafka.received) == list(range(200))

    run(empty_database, test)
