import subprocess
from collections.abc import Iterator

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
        subprocess.run(["alembic", "-c", "migrations/alembic.ini", "upgrade", "head"], check=True)
        yield url


@pytest.fixture
def client(database_url: str) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client
