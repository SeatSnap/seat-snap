from fastapi.testclient import TestClient


def test_chaos_can_be_changed_while_running(client: TestClient) -> None:
    response = client.post("/admin/chaos", json={"delay_ms": 200, "failure_rate": 0.5})
    assert response.json() == {"delay_ms": 200, "failure_rate": 0.5}

    provider = client.app.state.provider  # type: ignore[attr-defined]
    assert (provider.delay_ms, provider.failure_rate) == (200, 0.5)

    client.post("/admin/chaos", json={})
    assert (provider.delay_ms, provider.failure_rate) == (0, 0)


def test_impossible_values_are_refused(client: TestClient) -> None:
    for impossible in (2, -0.1, "0.5"):
        response = client.post("/admin/chaos", json={"failure_rate": impossible})
        assert response.status_code == 422
