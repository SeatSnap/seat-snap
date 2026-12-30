"""Integration tests run against a running stack: `make up`, then `make test-integration`.

They go through the public entry point, like a browser does. For steps that need the inside of the
stack (publish a duplicate message, query a database), use `docker compose exec`: Kafka and Postgres
are not published to the host.
"""

import os
from collections.abc import Iterator

import httpx
import pytest

BASE_URL = os.getenv("BASE_URL", "http://localhost:8080/api/")


@pytest.fixture(scope="session")
def api() -> Iterator[httpx.Client]:
    """HTTP client for the API. Use relative paths: api.get("events")."""
    with httpx.Client(base_url=BASE_URL, timeout=10) as client:
        yield client
