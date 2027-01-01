from typing import Any
from uuid import UUID, uuid4

import pytest

from app.domain.payments import PaymentHandlers
from app.domain.provider import MockProvider

from .conftest import Service, message


class CountingProvider(MockProvider):
    def __init__(self, failure_rate: float = 0) -> None:
        super().__init__(delay_ms=0, failure_rate=failure_rate)
        self.charged = 0
        self.refunded = 0

    async def authorize(self, card_last4: str) -> bool:
        self.charged += 1
        return await super().authorize(card_last4)

    async def refund(self) -> None:
        self.refunded += 1
        await super().refund()


@pytest.fixture
def provider() -> CountingProvider:
    return CountingProvider()


def authorize(booking_id: UUID, card: str = "4242", message_id: UUID | None = None) -> bytes:
    payload = {"booking_id": str(booking_id), "amount_cents": 15000, "card_last4": card}
    return message("payments.authorize", payload, message_id)


def refund(booking_id: UUID) -> bytes:
    return message("payments.refund", {"booking_id": str(booking_id)})


def answers(service: Service) -> list[str]:
    return [answer["type"] for answer in service.sent("evt.payments")]


def status(service: Service, booking_id: UUID) -> Any:
    return service.rows(
        "SELECT status, amount_cents FROM payments WHERE booking_id = %s", booking_id
    )


def test_authorize(service: Service, provider: CountingProvider) -> None:
    booking_id = uuid4()
    service.receive(PaymentHandlers(provider).by_type(), authorize(booking_id))

    assert status(service, booking_id) == [("AUTHORIZED", 15000)]
    [answer] = service.sent("evt.payments")
    assert answer["type"] == "payment.authorized"
    assert answer["aggregate_id"] == str(booking_id)
    assert answer["payload"].keys() == {"booking_id", "payment_id"}
    assert answer["correlation_id"] == "test-request"


def test_declined_card(service: Service, provider: CountingProvider) -> None:
    booking_id = uuid4()
    service.receive(PaymentHandlers(provider).by_type(), authorize(booking_id, card="0002"))

    assert status(service, booking_id) == [("DECLINED", 15000)]
    [answer] = service.sent("evt.payments")
    assert answer["type"] == "payment.declined"
    assert answer["payload"] == {"booking_id": str(booking_id), "reason": "card_declined"}


def test_same_message_twice_is_charged_once(service: Service, provider: CountingProvider) -> None:
    command = authorize(uuid4(), message_id=uuid4())
    service.receive(PaymentHandlers(provider).by_type(), command, command)

    assert provider.charged == 1
    assert answers(service) == ["payment.authorized"]


def test_two_messages_for_one_booking_are_charged_once(
    service: Service, provider: CountingProvider
) -> None:
    """The second protection: these have different message ids, so the inbox lets both in."""
    booking_id = uuid4()
    service.receive(
        PaymentHandlers(provider).by_type(), authorize(booking_id), authorize(booking_id)
    )

    assert provider.charged == 1
    first, second = service.sent("evt.payments")
    assert first["payload"] == second["payload"]


def test_refund_happens_once(service: Service, provider: CountingProvider) -> None:
    booking_id = uuid4()
    commands = [authorize(booking_id), refund(booking_id), refund(booking_id)]
    service.receive(PaymentHandlers(provider).by_type(), *commands)

    assert status(service, booking_id) == [("REFUNDED", 15000)]
    assert provider.refunded == 1
    assert answers(service) == ["payment.authorized", "payment.refunded", "payment.refunded"]


def test_late_authorize_after_refund_does_not_charge(
    service: Service, provider: CountingProvider
) -> None:
    booking_id = uuid4()
    commands = [authorize(booking_id), refund(booking_id), authorize(booking_id)]
    service.receive(PaymentHandlers(provider).by_type(), *commands)

    assert provider.charged == 1
    assert status(service, booking_id) == [("REFUNDED", 15000)]


@pytest.mark.parametrize("card", [None, "0002"])
def test_refund_without_a_payment_is_dead_lettered(
    service: Service, provider: CountingProvider, card: str | None
) -> None:
    booking_id = uuid4()
    commands = [authorize(booking_id, card)] if card else []
    service.receive(PaymentHandlers(provider).by_type(), *commands, refund(booking_id))

    assert provider.refunded == 0
    assert "payment.refunded" not in answers(service)
    [(error,)] = service.rows("SELECT error FROM dlq_messages")
    assert "no payment to refund" in error


def test_provider_that_always_fails(service: Service) -> None:
    provider = CountingProvider(failure_rate=1)
    booking_id = uuid4()
    service.receive(PaymentHandlers(provider).by_type(), authorize(booking_id))

    assert provider.charged == 5
    assert status(service, booking_id) == []
    assert answers(service) == []
    assert len(service.sent("cmd.payments.dlq")) == 1
