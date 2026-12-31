import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from httpx import Response

from app.domain.holds import expire_holds
from app.main import app


class Event:
    """An event with seats, plus shortcuts for the requests the tests repeat."""

    def __init__(
        self, client: TestClient, seat_count: int, on_sale_at: str = "2020-01-01T00:00:00Z"
    ) -> None:
        self.client = client
        self.id = str(uuid4())
        self.seat_ids = [str(uuid4()) for _ in range(seat_count)]
        seats = [
            {"seat_id": id, "section": "A", "row": "1", "number": i + 1, "price_cents": 1000}
            for i, id in enumerate(self.seat_ids)
        ]
        body = {"on_sale_at": on_sale_at, "seats": seats}
        assert client.put(f"/admin/events/{self.id}/seats", json=body).status_code == 204

    def hold(self, seat_ids: list[str], **changes: Any) -> Response:
        body = {
            "booking_id": str(uuid4()),
            "event_id": self.id,
            "user_id": str(uuid4()),
            "seat_ids": seat_ids,
            **changes,
        }
        return self.client.post("/holds", json=body)

    def statuses(self) -> list[str]:
        seats = self.client.get(f"/events/{self.id}/seats").json()["seats"]
        return [seat["status"] for seat in seats]


@pytest.fixture
def event(client: TestClient) -> Event:
    return Event(client, seat_count=3)


def hold_at_the_same_time(event: Event, requests: list[list[str]], database_url: str) -> list[int]:
    """Send all requests at once and return their status codes.

    Without help the first request would finish before the others arrive, and the test would
    pass even with broken code. So we lock the seat ourselves, wait until requests are queueing
    in the database, and only then let them all go.
    """
    url = database_url.replace("+psycopg", "")
    queueing = "SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = 'Lock'"

    with (
        ThreadPoolExecutor(max_workers=len(requests)) as pool,
        psycopg.connect(url, autocommit=True) as monitor,
    ):
        with psycopg.connect(url) as blocker:
            blocker.execute("SELECT 1 FROM seats WHERE id = %s FOR UPDATE", [requests[0][0]])
            responses = [pool.submit(event.hold, seat_ids) for seat_ids in requests]

            deadline = time.monotonic() + 10
            while monitor.execute(queueing).fetchone() < (10,):
                assert time.monotonic() < deadline, "the requests did not reach the database"
                time.sleep(0.02)
        # Leaving the block ends the blocker's transaction and unlocks the seat.
        return [response.result().status_code for response in responses]


def make_hold_overdue(database_url: str, hold_id: str) -> None:
    with psycopg.connect(database_url.replace("+psycopg", "")) as db:
        db.execute("UPDATE holds SET expires_at = now() WHERE id = %s", [hold_id])


def run_expiry(client: TestClient) -> None:
    async def expire() -> None:
        async with app.state.sessions.begin() as session:
            await expire_holds(session)

    assert client.portal is not None
    client.portal.call(expire)


def test_hold_reserves_the_seats_and_returns_the_price(event: Event) -> None:
    response = event.hold(event.seat_ids[:2])

    assert response.status_code == 201
    assert response.json()["amount_cents"] == 2000
    assert event.statuses() == ["HELD", "HELD", "AVAILABLE"]


def test_50_simultaneous_requests_for_one_seat_have_one_winner(
    event: Event, database_url: str
) -> None:
    seat = event.seat_ids[0]

    codes = hold_at_the_same_time(event, [[seat]] * 50, database_url)

    assert codes.count(201) == 1
    assert codes.count(409) == 49


def test_overlapping_requests_do_not_deadlock(event: Event, database_url: str) -> None:
    first, second, _ = event.seat_ids

    codes = hold_at_the_same_time(event, [[first, second], [second, first]] * 20, database_url)

    assert codes.count(201) == 1
    assert codes.count(409) == 39


def test_one_taken_seat_means_no_seat_is_held(event: Event) -> None:
    taken, free, _ = event.seat_ids
    event.hold([taken])

    response = event.hold([taken, free])

    assert response.status_code == 409
    assert response.json()["error"] == "seats_unavailable"
    assert response.json()["details"] == {"unavailable_seat_ids": [taken]}
    assert event.statuses() == ["HELD", "AVAILABLE", "AVAILABLE"]


def test_holds_are_rejected_before_the_sale_starts(client: TestClient) -> None:
    event = Event(client, seat_count=1, on_sale_at="2999-01-01T00:00:00Z")

    response = event.hold(event.seat_ids)

    assert response.status_code == 409
    assert response.json()["error"] == "not_on_sale"
    assert response.json()["details"] == {"on_sale_at": "2999-01-01T00:00:00Z"}
    assert event.statuses() == ["AVAILABLE"]


def test_repeating_a_request_returns_the_same_hold(event: Event) -> None:
    same = {"booking_id": str(uuid4()), "user_id": str(uuid4())}

    with ThreadPoolExecutor(max_workers=10) as pool:
        responses = list(pool.map(lambda _: event.hold(event.seat_ids[:1], **same), range(10)))

    assert {response.status_code for response in responses} == {201}
    assert len({response.json()["hold_id"] for response in responses}) == 1

    other_seats = event.hold(event.seat_ids[1:2], **same)
    assert other_seats.status_code == 422
    assert other_seats.json()["error"] == "idempotency_key_reused"


def test_confirm_sells_the_seats_and_can_be_repeated(client: TestClient, event: Event) -> None:
    hold_id = event.hold(event.seat_ids[:1]).json()["hold_id"]

    for _ in range(2):
        response = client.post(f"/holds/{hold_id}/confirm")
        assert response.status_code == 200
        assert response.json() == {"hold_id": hold_id, "status": "CONFIRMED"}

    assert event.statuses() == ["SOLD", "AVAILABLE", "AVAILABLE"]
    assert client.post(f"/holds/{hold_id}/release").json()["error"] == "invalid_state"


def test_release_makes_the_seats_available_again(client: TestClient, event: Event) -> None:
    hold_id = event.hold(event.seat_ids[:1]).json()["hold_id"]

    for _ in range(2):
        response = client.post(f"/holds/{hold_id}/release")
        assert response.status_code == 200
        assert response.json() == {"hold_id": hold_id, "status": "RELEASED"}

    assert client.post(f"/holds/{hold_id}/confirm").json()["error"] == "invalid_state"
    assert event.hold(event.seat_ids[:1]).status_code == 201


def test_releasing_twice_does_not_touch_the_next_hold(client: TestClient, event: Event) -> None:
    old_hold = event.hold(event.seat_ids[:1]).json()["hold_id"]
    client.post(f"/holds/{old_hold}/release")
    event.hold(event.seat_ids[:1])

    client.post(f"/holds/{old_hold}/release")

    assert event.statuses()[0] == "HELD"


def test_overdue_hold_cannot_be_confirmed_and_its_seats_are_released(
    client: TestClient, event: Event, database_url: str
) -> None:
    hold_id = event.hold(event.seat_ids[:1]).json()["hold_id"]
    still_valid = event.hold(event.seat_ids[1:2])
    assert still_valid.status_code == 201
    make_hold_overdue(database_url, hold_id)

    # Even before the expiry job runs, it is too late to confirm.
    assert client.post(f"/holds/{hold_id}/confirm").json()["error"] == "hold_expired"

    run_expiry(client)
    assert event.statuses() == ["AVAILABLE", "HELD", "AVAILABLE"]
    assert client.post(f"/holds/{hold_id}/confirm").json()["error"] == "hold_expired"


def test_unknown_event_and_hold_return_404(client: TestClient, event: Event) -> None:
    assert event.hold(event.seat_ids, event_id=str(uuid4())).status_code == 404
    assert client.post(f"/holds/{uuid4()}/confirm").status_code == 404
    assert client.post(f"/holds/{uuid4()}/release").status_code == 404
