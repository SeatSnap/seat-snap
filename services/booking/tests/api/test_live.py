import json
import time
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.api import live
from app.main import app
from tests.api.test_pay import Purchase, purchase

__all__ = ["purchase"]  # a fixture, pytest finds it here


def wait_until(check: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 5
    while not check():
        assert time.monotonic() < deadline, "waited too long"
        time.sleep(0.01)


def watchers(purchase: Purchase) -> int:
    return len(app.state.changes._waiting.get(purchase.id, ()))


class Stream:
    """Reads a stream in the background, like a browser. It ends with the booking."""

    def __init__(self, pool: ThreadPoolExecutor, purchase: Purchase) -> None:
        before = watchers(purchase)
        self._body: Future[str] = pool.submit(self._read, purchase)
        wait_until(lambda: watchers(purchase) == before + 1)

    @staticmethod
    def _read(purchase: Purchase) -> str:
        path = f"/bookings/{purchase.id}/stream"
        response = purchase.user.client.get(path, headers=purchase.user.headers)
        assert response.headers["content-type"].startswith("text/event-stream")
        return response.text

    def blocks(self) -> list[str]:
        return self._body.result(timeout=10).strip().split("\n\n")

    def bookings(self) -> list[Any]:
        events = [block.split("\n") for block in self.blocks() if not block.startswith(":")]
        assert all(name == "event: booking" for name, _ in events)
        return [json.loads(data.removeprefix("data: ")) for _, data in events]


def slowly(purchase: Purchase, *types: str) -> None:
    """Quick changes may arrive as one event. Here we want to see each of them."""
    for type in types:
        purchase.receive(type)
        time.sleep(0.2)


def test_every_change_is_sent_at_once(purchase: Purchase, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(live, "SILENCE_SECONDS", 60)  # so only real news can wake the streams
    with ThreadPoolExecutor() as pool:
        streams = [Stream(pool, purchase) for _ in range(2)]  # two tabs
        time.sleep(0.2)
        purchase.pay()
        time.sleep(0.2)
        slowly(purchase, "payment.authorized", "seats.confirmed", "ticket.issued")

        for stream in streams:
            bookings = stream.bookings()
            assert [booking["status"] for booking in bookings] == [
                "SEATS_HELD",
                "PAYMENT_REQUESTED",
                "PAID",
                "SEATS_CONFIRMED",
                "CONFIRMED",
            ]
            assert bookings[-1] == purchase.get()
    assert watchers(purchase) == 0


def test_a_silent_stream_is_kept_open_and_finds_missed_changes(
    purchase: Purchase, database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(live, "SILENCE_SECONDS", 0.05)
    with ThreadPoolExecutor() as pool:
        stream = Stream(pool, purchase)
        time.sleep(0.3)
        with psycopg.connect(database_url.replace("+psycopg", "")) as db:  # without a NOTIFY
            db.execute("UPDATE bookings SET status = 'CANCELLED' WHERE id = %s", [purchase.id])

        blocks = stream.blocks()
    assert ": still here" in blocks
    assert '"status":"CANCELLED"' in blocks[-1]


def test_finished_booking_is_sent_once(purchase: Purchase) -> None:
    purchase.receive("hold.expired")
    path = f"/bookings/{purchase.id}/stream"

    response = purchase.user.client.get(path, headers=purchase.user.headers)

    assert response.text.count("event: booking") == 1


def test_streams_are_private(purchase: Purchase, client: TestClient) -> None:
    path = f"/bookings/{purchase.id}/stream"

    response = client.get(path, headers={"X-User-Id": str(uuid4())})

    assert (response.status_code, response.json()["error"]) == (404, "not_found")
    assert client.get(path).status_code == 422
