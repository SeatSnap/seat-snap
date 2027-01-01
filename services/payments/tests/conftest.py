import asyncio
import json
import subprocess
from collections.abc import Iterator
from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from seatsnap_common.messaging import inbox as inbox_module
from seatsnap_common.messaging.inbox import Handler, Inbox
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from testcontainers.community.postgres import PostgresContainer

from app.db.models import MESSAGE_TABLES
from app.main import app

TOPIC = "cmd.payments"


@pytest.fixture(scope="session")
def database_url() -> Iterator[str]:
    """A real PostgreSQL in Docker, with the tables created by our migrations."""
    with (
        PostgresContainer("postgres:16.6-alpine", driver="psycopg") as postgres,
        pytest.MonkeyPatch.context() as env,
    ):
        url = postgres.get_connection_url()
        env.setenv("DATABASE_URL", url)
        # Nobody listens here. The tests hand the messages to the service themselves.
        env.setenv("KAFKA_BOOTSTRAP", "localhost:1")
        subprocess.run(["alembic", "-c", "migrations/alembic.ini", "upgrade", "head"], check=True)
        yield url


@pytest.fixture
def client(database_url: str) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


class Service:
    """Gives messages to the service as Kafka would, and looks at the result."""

    def __init__(self, database_url: str) -> None:
        self._url = database_url

    def receive(self, handlers: dict[str, Handler], *values: bytes, together: bool = False) -> None:
        async def run() -> None:
            engine = create_async_engine(self._url)
            sessions = async_sessionmaker(engine, expire_on_commit=False)
            inbox = Inbox(sessions, MESSAGE_TABLES, handlers)
            if together:
                await asyncio.gather(*(inbox.receive(TOPIC, "key", value) for value in values))
            else:
                for value in values:
                    await inbox.receive(TOPIC, "key", value)
            await engine.dispose()

        asyncio.run(run())

    def rows(self, query: str, *parameters: Any) -> list[Any]:
        with psycopg.connect(self._url.replace("+psycopg", "")) as db:
            return db.execute(query, parameters).fetchall()

    def sent(self, topic: str) -> list[dict[str, Any]]:
        rows = self.rows("SELECT message FROM outbox WHERE topic = %s ORDER BY id", topic)
        return [message for (message,) in rows]


@pytest.fixture
def service(database_url: str, monkeypatch: pytest.MonkeyPatch) -> Service:
    monkeypatch.setattr(inbox_module, "FIRST_WAIT_SECONDS", 0.001)
    with psycopg.connect(database_url.replace("+psycopg", "")) as db:
        db.execute("TRUNCATE payments, outbox, inbox, dlq_messages")
    return Service(database_url)


def message(type: str, payload: dict[str, Any], message_id: UUID | None = None) -> bytes:
    envelope = {
        "message_id": str(message_id or uuid4()),
        "type": type,
        "correlation_id": "test-request",
        "payload": payload,
    }
    return json.dumps(envelope).encode()
