from fastapi import FastAPI
from fastapi.testclient import TestClient

from seatsnap_common.correlation import CorrelationIdMiddleware, correlation_id
from seatsnap_common.errors import ApiError, register_error_handlers

app = FastAPI()
app.add_middleware(CorrelationIdMiddleware)
register_error_handlers(app)


@app.get("/current")
async def current() -> str | None:
    return correlation_id.get()


@app.get("/broken")
async def broken() -> None:
    raise ApiError(409, "invalid_state", "Not possible.")


client = TestClient(app)


def test_the_received_id_is_used_and_returned() -> None:
    response = client.get("/current", headers={"X-Correlation-Id": "abc"})

    assert response.json() == "abc"
    assert response.headers["X-Correlation-Id"] == "abc"


def test_a_missing_or_strange_id_is_replaced() -> None:
    for headers in ({}, {"X-Correlation-Id": "x" * 65}):
        response = client.get("/current", headers=headers)
        assert len(response.json()) == 36
        assert response.headers["X-Correlation-Id"] == response.json()


def test_errors_contain_the_id() -> None:
    response = client.get("/broken", headers={"X-Correlation-Id": "abc"})

    assert response.status_code == 409
    assert response.json() == {
        "error": "invalid_state",
        "message": "Not possible.",
        "correlation_id": "abc",
        "details": None,
    }
