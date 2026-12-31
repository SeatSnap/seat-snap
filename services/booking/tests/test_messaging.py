import asyncio
from uuid import uuid4

import pytest

from app.messaging import MessagePublisher, build_message


def test_message_has_the_agreed_envelope() -> None:
    booking_id = uuid4()

    message = build_message("booking.created", booking_id, {"booking_id": booking_id})

    assert set(message) == {
        "message_id",
        "type",
        "occurred_at",
        "aggregate_id",
        "correlation_id",
        "payload",
    }
    assert message["type"] == "booking.created"
    assert message["aggregate_id"] == str(booking_id)
    assert message["payload"] == {"booking_id": str(booking_id)}


def test_kafka_being_down_is_logged_and_does_not_raise(caplog: pytest.LogCaptureFixture) -> None:
    async def publish() -> None:
        publisher = MessagePublisher("localhost:1")
        await publisher.publish("evt.booking", "booking.created", uuid4(), {})
        await publisher.close()

    asyncio.run(publish())

    assert "could not publish booking.created" in caplog.text
