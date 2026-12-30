"""Wiring check: frontend -> gateway. The saga, compensation, duplicate and reindex tests go next to
this file as those flows land.
"""

import httpx


def test_api_is_ready(api: httpx.Client) -> None:
    assert api.get("health").status_code == 200


def test_events_are_listed(api: httpx.Client) -> None:
    response = api.get("events")

    assert response.status_code == 200
    assert isinstance(response.json(), list)
