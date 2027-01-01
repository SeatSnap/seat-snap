from concurrent.futures import ThreadPoolExecutor
from typing import Any
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from seatsnap_common.http import ServiceClient

from app.main import app
from tests.conftest import Outbox

EXPIRES_AT = "2027-01-08T18:05:00Z"


class FakeInventory:
    """Plays the inventory service. Tests choose its answer and look at what it received."""

    def __init__(self) -> None:
        self.answer = httpx.Response(200)
        self.requests: list[httpx.Request] = []
        self.expires_at = EXPIRES_AT
        self.accept()

    def accept(self) -> None:
        body = {"hold_id": str(uuid4()), "expires_at": self.expires_at, "amount_cents": 2000}
        self.answer = httpx.Response(201, json=body)

    def reject(self, status: int, error: str, details: dict[str, Any]) -> None:
        body = {"error": error, "message": "No.", "details": details}
        self.answer = httpx.Response(status, json=body)

    def break_down(self) -> None:
        self.answer = httpx.Response(500)

    def install(self) -> None:
        """Make the running app talk to this fake."""
        transport = httpx.MockTransport(self.handle)
        app.state.inventory = ServiceClient("inventory", "http://inventory", transport=transport)

    async def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.answer


@pytest.fixture
def inventory(client: TestClient) -> FakeInventory:
    fake = FakeInventory()
    fake.install()
    return fake


class User:
    """A user who wants two seats. Repeating book() repeats the same request."""

    def __init__(self, client: TestClient) -> None:
        self.client = client
        self.headers = {"X-User-Id": str(uuid4()), "Idempotency-Key": str(uuid4())}
        self.body = {"event_id": str(uuid4()), "seat_ids": [str(uuid4()), str(uuid4())]}

    def book(self) -> httpx.Response:
        return self.client.post("/bookings", json=self.body, headers=self.headers)

    def get(self, booking_id: str) -> httpx.Response:
        return self.client.get(f"/bookings/{booking_id}", headers=self.headers)


@pytest.fixture
def user(client: TestClient, inventory: FakeInventory) -> User:
    return User(client)


def test_booking_holds_the_seats_and_can_be_looked_up(user: User) -> None:
    created = user.book()

    assert created.status_code == 201
    booking_id = created.json()["booking_id"]
    expected = {
        "booking_id": booking_id,
        "status": "SEATS_HELD",
        "hold_expires_at": EXPIRES_AT,
        "amount_cents": 2000,
    }
    assert created.json() == expected

    found = user.get(booking_id)
    assert found.status_code == 200
    assert found.json().items() >= {**expected, **user.body}.items()


def test_a_new_booking_is_announced_once(user: User, outbox: Outbox) -> None:
    user.headers["X-Correlation-Id"] = "abc"
    booking_id = user.book().json()["booking_id"]
    user.book()

    [(topic, message)] = outbox.messages(key=booking_id)
    assert topic == "evt.booking"
    assert message["type"] == "booking.created"
    assert message["aggregate_id"] == booking_id
    assert message["correlation_id"] == "abc"
    assert message["payload"] == {
        "booking_id": booking_id,
        "user_id": user.headers["X-User-Id"],
        "amount_cents": 2000,
        "hold_expires_at": "2027-01-08T18:05:00+00:00",
        **user.body,
    }


def test_parallel_repeats_create_one_booking(user: User, outbox: Outbox) -> None:
    with ThreadPoolExecutor(max_workers=10) as pool:
        responses = list(pool.map(lambda _: user.book(), range(10)))

    assert {response.status_code for response in responses} == {201}
    [booking_id] = {response.json()["booking_id"] for response in responses}
    assert len(outbox.messages(key=booking_id)) == 1


def test_same_key_for_other_seats_is_refused(user: User) -> None:
    user.book()
    user.body = {**user.body, "seat_ids": [str(uuid4())]}

    response = user.book()

    assert response.status_code == 422
    assert response.json()["error"] == "idempotency_key_reused"


def test_taken_seats_are_reported_and_nothing_is_booked(
    user: User, inventory: FakeInventory, outbox: Outbox
) -> None:
    before = len(outbox.messages())
    details = {"unavailable_seat_ids": user.body["seat_ids"][:1]}
    inventory.reject(409, "seats_unavailable", details)

    response = user.book()

    assert response.status_code == 409
    assert response.json()["error"] == "seats_unavailable"
    assert response.json()["details"] == details
    assert len(outbox.messages()) == before


def test_inventory_down_gives_a_clear_error_and_a_retry_continues(
    user: User, inventory: FakeInventory
) -> None:
    inventory.break_down()
    user.headers["X-Correlation-Id"] = "abc"

    response = user.book()

    assert response.status_code == 503
    assert response.json()["error"] == "inventory_unavailable"
    assert response.json()["correlation_id"] == "abc"

    inventory.accept()
    assert user.book().status_code == 201

    # Both times inventory got the same booking id, so it can recognise the retry.
    first, second = inventory.requests
    assert first.content == second.content
    assert first.headers["X-Correlation-Id"] == "abc"


def test_other_users_cannot_see_the_booking(user: User, client: TestClient) -> None:
    booking_id = user.book().json()["booking_id"]

    assert User(client).get(booking_id).status_code == 404
    assert user.get(str(uuid4())).status_code == 404


def test_missing_headers_are_a_validation_error(user: User) -> None:
    del user.headers["Idempotency-Key"]

    response = user.book()

    assert response.status_code == 422
    assert response.json()["error"] == "validation_error"
