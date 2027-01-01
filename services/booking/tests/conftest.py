import subprocess
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from testcontainers.community.postgres import PostgresContainer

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
