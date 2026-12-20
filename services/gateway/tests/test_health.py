from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_live() -> None:
    assert client.get("/health/live").json()["status"] == "ok"


def test_ready() -> None:
    assert client.get("/health/ready").json()["status"] == "ok"


def test_events_stub() -> None:
    assert client.get("/events").json() == []
