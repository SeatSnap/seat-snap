"""Tests of the shared inbox. They are here because it needs the tables of a service."""

from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from .conftest import TOPIC, Service, message


class FailingHandler:
    """Fails a number of times, each time after it already changed something."""

    def __init__(self, failures: int) -> None:
        self.failures = failures
        self.calls = 0

    async def __call__(self, session: AsyncSession, payload: dict[str, Any]) -> None:
        self.calls += 1
        await session.execute(
            text(
                "INSERT INTO payments (id, booking_id, amount_cents, status)"
                " VALUES (gen_random_uuid(), gen_random_uuid(), 1, 'DECLINED')"
            )
        )
        if self.calls <= self.failures:
            raise RuntimeError("not today")


def changes(service: Service) -> int:
    count: int = service.rows("SELECT count(*) FROM payments")[0][0]
    return count


def test_a_temporary_failure_is_retried(service: Service) -> None:
    handler = FailingHandler(failures=2)
    service.receive({"test": handler}, message("test", {}))

    assert handler.calls == 3
    assert changes(service) == 1, "the changes of the failed attempts must be undone"
    assert service.rows("SELECT * FROM dlq_messages") == []


def test_a_message_that_keeps_failing_does_not_block_the_next(service: Service) -> None:
    handler = FailingHandler(failures=5)
    bad = message("test", {"number": 1})
    service.receive({"test": handler}, bad, message("test", {"number": 2}))

    assert handler.calls == 6
    assert changes(service) == 1
    [(topic, key, value, error)] = service.rows("SELECT topic, key, value, error FROM dlq_messages")
    assert (topic, key, value.encode()) == (TOPIC, "key", bad)
    assert "not today" in error
    [dead] = service.sent(f"{TOPIC}.dlq")
    assert dead["value"].encode() == bad


def test_parallel_duplicates_are_handled_once(service: Service) -> None:
    handler = FailingHandler(failures=0)
    service.receive({"test": handler}, *[message("test", {}, uuid4())] * 10, together=True)

    assert handler.calls == 1
    assert changes(service) == 1


@pytest.mark.parametrize(
    "value", [b"", b"not json", b"[]", b'{"type": "test"}', b"\xff\x00", b'{"message_id": 5}']
)
def test_unreadable_message_is_dead_lettered(service: Service, value: bytes) -> None:
    service.receive({"test": FailingHandler(0)}, value)

    assert len(service.rows("SELECT * FROM dlq_messages")) == 1


def test_unknown_type_is_ignored(service: Service) -> None:
    service.receive({"test": FailingHandler(0)}, message("something.else", {}))

    assert changes(service) == 0
    assert service.rows("SELECT * FROM dlq_messages") == []


def test_dead_letter_can_be_sent_again(service: Service, client: TestClient) -> None:
    handler = FailingHandler(failures=5)
    original = message("test", {})
    service.receive({"test": handler}, original)

    [listed] = client.get("/admin/dlq").json()
    assert (listed["topic"], listed["redriven_at"]) == (TOPIC, None)

    response = client.post(f"/admin/dlq/{listed['id']}/redrive")
    assert response.status_code == 202
    assert response.json()["redriven_at"] is not None
    again = client.post(f"/admin/dlq/{listed['id']}/redrive")
    assert (again.status_code, again.json()["error"]) == (409, "invalid_state")
    assert len(service.sent(TOPIC)) == 1

    # The cause is fixed (the handler works now), so this time it is handled.
    service.receive({"test": handler}, original)
    assert changes(service) == 1


def test_dead_letter_that_can_not_be_sent_again(service: Service, client: TestClient) -> None:
    service.receive({}, b"not json")
    [listed] = client.get("/admin/dlq").json()

    assert client.post(f"/admin/dlq/{listed['id']}/redrive").status_code == 409
    assert client.post("/admin/dlq/999999/redrive").status_code == 404
