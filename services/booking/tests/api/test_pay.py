"""A whole purchase. The tests play the other services: they send the answers."""

from concurrent.futures import ThreadPoolExecutor
from typing import Any
from uuid import uuid4

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.api.test_bookings import FakeInventory, User
from tests.conftest import Outbox, deliver


class Purchase:
    """A booking with held seats, seen by its user and by the other services."""

    def __init__(self, user: User, outbox: Outbox) -> None:
        self.user = user
        self.outbox = outbox
        self.id: str = user.book().json()["booking_id"]
        self.key = str(uuid4())

    def pay(self, card: str = "4242", key: str | None = None) -> httpx.Response:
        headers = {**self.user.headers, "Idempotency-Key": key or self.key}
        body = {"card_last4": card}
        return self.user.client.post(f"/bookings/{self.id}/pay", json=body, headers=headers)

    def receive(self, *types: str, times: int = 1) -> None:
        for type in types:
            deliver(self.user.client, type, {"booking_id": self.id}, times)

    def get(self) -> Any:
        return self.user.get(self.id).json()

    @property
    def status(self) -> str:
        return str(self.get()["status"])

    @property
    def steps(self) -> dict[str, str]:
        return {step["step"]: step["status"] for step in self.get()["steps"]}

    def commands(self) -> list[tuple[str, str]]:
        messages = self.outbox.messages(key=self.id)
        return [(topic, message["type"]) for topic, message in messages if topic[:4] == "cmd."]


@pytest.fixture
def purchase(client: TestClient, outbox: Outbox) -> Purchase:
    inventory = FakeInventory()
    inventory.expires_at = "2999-01-01T00:00:00Z"
    inventory.accept()
    inventory.install()
    return Purchase(User(client), outbox)


def test_successful_purchase(purchase: Purchase) -> None:
    assert purchase.steps == {
        "seats_held": "done",
        "payment": "pending",
        "seats_confirmed": "pending",
        "ticket_issued": "pending",
    }

    response = purchase.pay()
    assert response.status_code == 202
    assert response.json() == {"booking_id": purchase.id, "status": "PAYMENT_REQUESTED"}
    assert purchase.status == "PAYMENT_REQUESTED"

    for answer, status in [
        ("payment.authorized", "PAID"),
        ("seats.confirmed", "SEATS_CONFIRMED"),
        ("ticket.issued", "CONFIRMED"),
    ]:
        purchase.receive(answer)
        assert purchase.status == status

    assert set(purchase.steps.values()) == {"done"}
    assert all(step["at"] for step in purchase.get()["steps"])
    assert purchase.commands() == [
        ("cmd.payments", "payments.authorize"),
        ("cmd.inventory", "inventory.confirm"),
        ("cmd.tickets", "tickets.issue"),
    ]


def test_commands_have_the_agreed_payload(purchase: Purchase) -> None:
    purchase.pay()
    purchase.receive("payment.authorized", "seats.confirmed")

    messages = [message for _, message in purchase.outbox.messages(key=purchase.id)]
    payloads = {message["type"]: message["payload"] for message in messages}
    booking = {"booking_id": purchase.id}
    assert payloads["payments.authorize"] == {
        **booking,
        "amount_cents": 2000,
        "card_last4": "4242",
    }
    assert payloads["inventory.confirm"].keys() == {"booking_id", "hold_id"}
    assert payloads["tickets.issue"] == {
        **booking,
        "user_id": purchase.user.headers["X-User-Id"],
        **purchase.user.body,
    }


def test_declined_card_releases_the_seats(purchase: Purchase) -> None:
    purchase.pay(card="0002")
    purchase.receive("payment.declined")
    assert purchase.status == "COMPENSATING"

    purchase.receive("seats.released")
    assert purchase.status == "CANCELLED"
    assert purchase.steps["payment"] == "failed"
    assert purchase.steps["seats_held"] == "compensated"
    assert ("cmd.payments", "payments.refund") not in purchase.commands()


def test_hold_that_expires_during_the_payment_is_refunded(purchase: Purchase) -> None:
    purchase.pay()
    purchase.receive("hold.expired")
    assert purchase.status == "PAYMENT_REQUESTED", "the payment may still succeed"

    purchase.receive("payment.authorized", "seats.confirm_failed")
    assert purchase.commands()[-1] == ("cmd.payments", "payments.refund")
    purchase.receive("payment.refunded")
    assert purchase.status == "CANCELLED"
    assert purchase.steps["payment"] == "compensated"


@pytest.mark.parametrize("first", ["payment.refunded", "seats.released"])
def test_failed_ticket_undoes_everything(purchase: Purchase, first: str) -> None:
    purchase.pay()
    purchase.receive("payment.authorized", "seats.confirmed", "ticket.failed")

    purchase.receive(first)
    assert purchase.status == "COMPENSATING", "it has to wait for both answers, in any order"
    purchase.receive("payment.refunded", "seats.released")

    assert purchase.status == "CANCELLED"
    assert purchase.steps == {
        "seats_held": "compensated",
        "payment": "compensated",
        "seats_confirmed": "compensated",
        "ticket_issued": "failed",
    }


def test_duplicate_answers_send_one_command(purchase: Purchase) -> None:
    purchase.pay()
    purchase.receive("payment.authorized", times=3)  # the same message three times
    purchase.receive("payment.authorized")  # and another message with the same content

    assert purchase.commands().count(("cmd.inventory", "inventory.confirm")) == 1


def test_impatient_user_pays_once(purchase: Purchase) -> None:
    with ThreadPoolExecutor(max_workers=10) as pool:
        codes = list(pool.map(lambda _: purchase.pay().status_code, range(10)))

    assert set(codes) == {202}
    other_tab = purchase.pay(key=str(uuid4()))
    assert (other_tab.status_code, other_tab.json()["error"]) == (409, "invalid_state")
    other_card = purchase.pay(card="1111")
    assert (other_card.status_code, other_card.json()["error"]) == (409, "idempotency_key_reused")
    assert purchase.commands() == [("cmd.payments", "payments.authorize")]


def test_too_late_to_pay(purchase: Purchase, database_url: str) -> None:
    with psycopg.connect(database_url.replace("+psycopg", "")) as db:
        db.execute("UPDATE bookings SET hold_expires_at = now() WHERE id = %s", [purchase.id])
    assert purchase.pay().json()["error"] == "hold_expired"

    purchase.receive("hold.expired")
    assert purchase.status == "CANCELLED"
    assert purchase.pay().json()["error"] == "hold_expired"
    assert purchase.commands() == []


def test_only_the_owner_can_pay(purchase: Purchase) -> None:
    purchase.user.headers["X-User-Id"] = str(uuid4())

    assert purchase.pay().status_code == 404


@pytest.mark.parametrize("card", ["", "123", "4242424242424242", "abcd", "123\n"])
def test_only_the_last_four_digits_are_accepted(purchase: Purchase, card: str) -> None:
    assert purchase.pay(card=card).status_code == 422


def test_message_for_an_unknown_booking_is_ignored(client: TestClient) -> None:
    deliver(client, "hold.expired", {"booking_id": str(uuid4())})

    assert client.get("/admin/dlq").json() == []
