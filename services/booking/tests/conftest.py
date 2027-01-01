import json
import subprocess
from collections.abc import Iterator
from typing import Any
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from seatsnap_common.messaging.inbox import Inbox
from testcontainers.community.postgres import PostgresContainer

from app.db.models import MESSAGE_TABLES
from app.domain.purchase import handlers
from app.main import app


@pytest.fixture(scope="session")
def database_url() -> Iterator[str]:
    """A real PostgreSQL in Docker, with the tables created by our migrations."""
    with (
        PostgresContainer("postgres:16.6-alpine", driver="psycopg") as postgres,
        pytest.MonkeyPatch.context() as env,
    ):
        url = postgres.get_connection_url()
        env.setenv("DATABASE_URL", url)
        # Nobody listens here. Without Kafka the messages simply stay in the outbox.
        env.setenv("KAFKA_BOOTSTRAP", "localhost:1")
        subprocess.run(["alembic", "-c", "migrations/alembic.ini", "upgrade", "head"], check=True)
        yield url


@pytest.fixture
def client(database_url: str) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


class Outbox:
    """Reads the messages that are waiting in the outbox table."""

    def __init__(self, database_url: str) -> None:
        self._url = database_url.replace("+psycopg", "")

    def messages(self, key: str | None = None) -> list[tuple[str, dict[str, Any]]]:
        query = "SELECT topic, message FROM outbox WHERE key = %s OR %s ORDER BY id"
        with psycopg.connect(self._url) as db:
            return db.execute(query, [key, key is None]).fetchall()


@pytest.fixture
def outbox(database_url: str) -> Outbox:
    return Outbox(database_url)


def deliver(client: TestClient, type: str, payload: dict[str, Any], times: int = 1) -> None:
    """Give the service a message, as if it came from Kafka. times > 1 repeats the same one."""
    message = {"message_id": str(uuid4()), "type": type, "payload": payload}
    inbox = Inbox(app.state.sessions, MESSAGE_TABLES, handlers())
    assert client.portal is not None
    for _ in range(times):
        client.portal.call(inbox.receive, "test", "key", json.dumps(message).encode())
