"""The commands from booking, and the messages that other services rely on."""

from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from tests.api.test_holds import Event, make_hold_overdue, run_expiry
from tests.conftest import Outbox, deliver


class HeldSeats:
    def __init__(self, client: TestClient, outbox: Outbox) -> None:
        self.client = client
        self.outbox = outbox
        self.event = Event(client, seat_count=2)
        self.booking_id = str(uuid4())
        response = self.event.hold(self.event.seat_ids, booking_id=self.booking_id)
        self.hold_id: str = response.json()["hold_id"]

    def command(self, type: str, times: int = 1, hold_id: str | None = None) -> None:
        payload = {"booking_id": self.booking_id, "hold_id": hold_id or self.hold_id}
        deliver(self.client, type, payload, times)

    def answers(self) -> list[tuple[str, dict[str, Any]]]:
        """What booking gets to hear."""
        messages = [message for _, message in self.outbox.messages(key=self.booking_id)]
        ids = {"booking_id": self.booking_id}
        assert all(message["payload"].items() >= ids.items() for message in messages)
        return [(message["type"], message["payload"]) for message in messages]

    def answer_types(self) -> list[str]:
        return [type for type, _ in self.answers()]

    def seat_messages(self) -> list[tuple[str, int, str | None]]:
        """What the seat map gets to hear about the first seat: type, version, reason."""
        seat = self.event.seat_ids[0]
        messages = [message for _, message in self.outbox.messages(key=seat)]
        for message in messages:
            assert message["payload"]["event_id"] == self.event.id
            assert message["payload"]["seat_id"] == seat
            assert message["correlation_id"]
        return [
            (message["type"], message["payload"]["version"], message["payload"].get("reason"))
            for message in messages
        ]


@pytest.fixture
def held(client: TestClient, outbox: Outbox) -> HeldSeats:
    return HeldSeats(client, outbox)


def test_confirm_sells_the_seats(held: HeldSeats) -> None:
    held.command("inventory.confirm", times=2)

    assert held.event.statuses() == ["SOLD", "SOLD"]
    assert held.answer_types() == ["seats.confirmed"]
    assert held.seat_messages() == [("seat.held", 2, None), ("seat.sold", 3, None)]


def test_release_after_a_declined_payment(held: HeldSeats) -> None:
    held.command("inventory.release")

    assert held.event.statuses() == ["AVAILABLE", "AVAILABLE"]
    assert held.answer_types() == ["seats.released"]
    assert held.seat_messages()[-1] == ("seat.released", 3, "payment_declined")


def test_release_takes_back_sold_seats_when_the_ticket_failed(held: HeldSeats) -> None:
    held.command("inventory.confirm")
    held.command("inventory.release")

    assert held.event.statuses() == ["AVAILABLE", "AVAILABLE"]
    assert held.answer_types() == ["seats.confirmed", "seats.released"]
    assert held.seat_messages()[-1] == ("seat.released", 4, "ticket_failed")


def test_expired_hold(held: HeldSeats, database_url: str) -> None:
    make_hold_overdue(database_url, held.hold_id)
    run_expiry(held.client)
    assert held.answer_types() == ["hold.expired"]
    assert held.seat_messages()[-1] == ("seat.released", 3, "expired")

    held.command("inventory.confirm")
    held.command("inventory.release")

    failed, released = held.answers()[1:]
    assert (failed[0], failed[1]["reason"]) == ("seats.confirm_failed", "hold_expired")
    assert released[0] == "seats.released"


def test_release_does_not_touch_the_next_owner_of_the_seats(held: HeldSeats) -> None:
    held.command("inventory.release")
    held.event.hold(held.event.seat_ids)
    held.command("inventory.release")

    assert held.event.statuses() == ["HELD", "HELD"]
    assert held.answer_types() == ["seats.released", "seats.released"]


def test_commands_for_an_unknown_hold_get_an_answer_too(held: HeldSeats) -> None:
    held.command("inventory.confirm", hold_id=str(uuid4()))
    held.command("inventory.release", hold_id=str(uuid4()))

    assert held.answer_types() == ["seats.confirm_failed", "seats.released"]


def test_rejected_hold_sends_nothing(held: HeldSeats, outbox: Outbox) -> None:
    before = len(outbox.messages())
    assert held.event.hold(held.event.seat_ids).status_code == 409

    assert len(outbox.messages()) == before
