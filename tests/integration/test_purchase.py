"""The four reliability tests of week 2 (issue #50): whole purchases in the real stack.

The tickets service does not answer yet, so the tests send `ticket.issued` themselves. Once it
does, remove `Purchase.issue_ticket` and count the tickets in its database.
"""

import json
import os
from collections.abc import Iterator
from typing import Any
from uuid import uuid4

import pytest
import stack

pytestmark = pytest.mark.skipif(
    "localhost" not in os.getenv("BASE_URL", "localhost"),
    reason="needs docker access to the stack, so only the local one",
)


class Purchase:
    """A user who has reserved one seat of a new event."""

    def __init__(self) -> None:
        self.event_id, self.seat_id, self.user_id = (str(uuid4()) for _ in range(3))
        seat = {"seat_id": self.seat_id, "section": "A", "row": "1", "number": 1}
        sale = {"on_sale_at": "2026-01-01T00:00:00Z", "seats": [{**seat, "price_cents": 15000}]}
        stack.request("inventory", "PUT", f"/admin/events/{self.event_id}/seats", sale)
        body = {"event_id": self.event_id, "seat_ids": [self.seat_id]}
        booking = stack.request("booking", "POST", "/bookings", body, self._headers())
        self.id: str = booking["booking_id"]

    def _headers(self) -> dict[str, str]:
        return {"X-User-Id": self.user_id, "Idempotency-Key": str(uuid4())}

    def pay(self, card: str) -> None:
        path = f"/bookings/{self.id}/pay"
        stack.request("booking", "POST", path, {"card_last4": card}, self._headers())

    def issue_ticket(self) -> None:
        payload = {"booking_id": self.id, "ticket_ids": []}
        stack.publish("evt.tickets", self.id, stack.message("ticket.issued", payload))

    def status(self) -> str:
        [status] = stack.query("booking", f"SELECT status FROM bookings WHERE id = '{self.id}'")
        return status

    def wait_for(self, status: str) -> None:
        stack.wait_until(lambda: self.status() == status, f"booking {status}")

    def seat_status(self) -> Any:
        event = stack.request("inventory", "GET", f"/events/{self.event_id}/seats")
        return event["seats"][0]["status"]

    def payments(self) -> list[str]:
        """The status of every payment of this booking."""
        return stack.query(
            "payments", f"SELECT status FROM payments WHERE booking_id = '{self.id}'"
        )

    def sent(self, service: str, type: str) -> list[dict[str, Any]]:
        """The messages of one type that a service sent about this booking."""
        rows = stack.query(
            service,
            f"SELECT message FROM outbox WHERE key = '{self.id}' AND message->>'type' = '{type}'",
        )
        return [json.loads(row) for row in rows]


@pytest.fixture
def slow_payments() -> Iterator[None]:
    stack.request("payments", "POST", "/admin/chaos", {"delay_ms": 5000})
    yield
    stack.request("payments", "POST", "/admin/chaos", {})


@pytest.fixture
def restart_booking() -> Iterator[None]:
    """Never leave the stack without the booking service, also not after a failure."""
    yield
    stack.compose("start", "booking")


def test_successful_purchase() -> None:
    purchase = Purchase()
    purchase.pay("4242")
    purchase.wait_for("SEATS_CONFIRMED")
    purchase.issue_ticket()
    purchase.wait_for("CONFIRMED")

    assert purchase.seat_status() == "SOLD"
    assert purchase.payments() == ["AUTHORIZED"]


def test_declined_card_releases_the_seats() -> None:
    purchase = Purchase()
    purchase.pay("0002")
    purchase.wait_for("CANCELLED")

    assert purchase.seat_status() == "AVAILABLE"
    assert purchase.payments() == ["DECLINED"]
    assert purchase.sent("booking", "tickets.issue") == []


def test_booking_service_is_killed_during_the_payment(
    slow_payments: None, restart_booking: None
) -> None:
    purchase = Purchase()
    purchase.pay("4242")
    stack.wait_until(
        lambda: (
            stack.query(
                "booking",
                f"SELECT 1 FROM outbox WHERE key = '{purchase.id}' AND published_at IS NOT NULL"
                " AND message->>'type' = 'payments.authorize'",
            )
            == ["1"]
        ),
        "the payment command in Kafka",
    )
    stack.compose("kill", "booking")
    stack.wait_until(lambda: purchase.payments() == ["AUTHORIZED"], "the payment")
    assert purchase.status() == "PAYMENT_REQUESTED", "booking must not know about it yet"

    stack.compose("start", "booking")
    purchase.wait_for("SEATS_CONFIRMED")
    purchase.issue_ticket()
    purchase.wait_for("CONFIRMED")

    assert purchase.seat_status() == "SOLD"
    assert purchase.payments() == ["AUTHORIZED"]
    assert len(purchase.sent("booking", "tickets.issue")) == 1


def test_duplicate_messages_have_no_effect() -> None:
    purchase = Purchase()
    purchase.pay("4242")
    purchase.wait_for("SEATS_CONFIRMED")
    [original] = purchase.sent("payments", "payment.authorized")

    # The same message twice, then the same content as a new message.
    copy = {**original, "message_id": str(uuid4())}
    stack.publish("evt.payments", purchase.id, original, original, copy)
    # Messages with the same key are handled in order: after the copy, all three are done.
    handled = f"SELECT 1 FROM inbox WHERE message_id = '{copy['message_id']}'"
    stack.wait_until(lambda: stack.query("booking", handled) == ["1"], "the duplicates")

    assert purchase.status() == "SEATS_CONFIRMED"
    assert len(purchase.sent("booking", "tickets.issue")) == 1
    assert purchase.payments() == ["AUTHORIZED"]
