from typing import Any
from uuid import uuid4

from fastapi.testclient import TestClient

ON_SALE_AT = "2026-01-08T18:00:00Z"


def seat(number: int, **changes: Any) -> dict[str, Any]:
    return {
        "seat_id": str(uuid4()),
        "section": "A",
        "row": "1",
        "number": number,
        "price_cents": 15000,
        **changes,
    }


def put_seats(client: TestClient, event_id: str, seats: list[dict[str, Any]]) -> int:
    body = {"on_sale_at": ON_SALE_AT, "seats": seats}
    return client.put(f"/admin/events/{event_id}/seats", json=body).status_code


def test_seats_are_returned_in_order_and_available(client: TestClient) -> None:
    event_id = str(uuid4())
    second, first = seat(2), seat(1)
    assert put_seats(client, event_id, [second, first]) == 204

    response = client.get(f"/events/{event_id}/seats")

    assert response.status_code == 200
    assert response.json() == {
        "event_id": event_id,
        "on_sale_at": ON_SALE_AT,
        "seats": [
            {**first, "status": "AVAILABLE", "version": 1},
            {**second, "status": "AVAILABLE", "version": 1},
        ],
    }


def test_unknown_event_returns_404_in_the_agreed_shape(client: TestClient) -> None:
    response = client.get(f"/events/{uuid4()}/seats", headers={"X-Correlation-Id": "abc"})

    assert response.status_code == 404
    assert response.json() == {
        "error": "not_found",
        "message": "This event does not exist.",
        "correlation_id": "abc",
        "details": None,
    }


def test_repeating_the_seed_keeps_existing_seats(client: TestClient) -> None:
    event_id = str(uuid4())
    held, added_later = seat(1), seat(2)
    put_seats(client, event_id, [held])
    hold = {"booking_id": str(uuid4()), "event_id": event_id, "user_id": str(uuid4())}
    response = client.post("/holds", json={**hold, "seat_ids": [held["seat_id"]]})
    assert response.status_code == 201

    assert put_seats(client, event_id, [held, added_later]) == 204

    seats = client.get(f"/events/{event_id}/seats").json()["seats"]
    assert [s["status"] for s in seats] == ["HELD", "AVAILABLE"]


def test_conflicting_seat_changes_nothing(client: TestClient) -> None:
    event_id = str(uuid4())
    put_seats(client, event_id, [seat(1)])

    # A new seat 2, plus a different id for the already used position 1.
    assert put_seats(client, event_id, [seat(2), seat(1)]) == 409

    assert len(client.get(f"/events/{event_id}/seats").json()["seats"]) == 1


def test_seat_id_is_used_only_once(client: TestClient) -> None:
    same_seat = seat(1)
    assert put_seats(client, str(uuid4()), [same_seat, same_seat]) == 409
    assert put_seats(client, str(uuid4()), [same_seat]) == 204
    assert put_seats(client, str(uuid4()), [same_seat]) == 409


def test_invalid_seats_are_rejected(client: TestClient) -> None:
    for seats in ([], [seat(0)], [seat(1, price_cents=0)]):
        response = client.put(
            f"/admin/events/{uuid4()}/seats", json={"on_sale_at": ON_SALE_AT, "seats": seats}
        )
        assert response.status_code == 422
        assert response.json()["error"] == "validation_error"


def test_unreadable_body_is_a_validation_error(client: TestClient) -> None:
    response = client.put(
        f"/admin/events/{uuid4()}/seats",
        content=b"\x00\xff",
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 422
    assert response.json()["error"] == "validation_error"
