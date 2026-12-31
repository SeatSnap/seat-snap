import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
import pytest

from seatsnap_common.correlation import correlation_id
from seatsnap_common.http import ServiceClient, ServiceError, ServiceUnavailableError

Handler = Callable[[httpx.Request], Awaitable[httpx.Response]]


def call(handler: Handler, timeout: float = 2.0) -> Any:
    """Call a fake inventory service, played by the handler."""

    async def run() -> Any:
        client = ServiceClient(
            "inventory", "http://inventory", timeout, httpx.MockTransport(handler)
        )
        try:
            return await client.request("POST", "/holds", json={"seat_ids": ["a"]})
        finally:
            await client.close()

    return asyncio.run(run())


def test_returns_the_json_answer() -> None:
    async def inventory(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "http://inventory/holds"
        assert request.content == b'{"seat_ids":["a"]}'
        return httpx.Response(201, json={"hold_id": "1"})

    assert call(inventory) == {"hold_id": "1"}


def test_an_empty_answer_is_none() -> None:
    async def inventory(request: httpx.Request) -> httpx.Response:
        return httpx.Response(204)

    assert call(inventory) is None


def test_passes_the_correlation_id_on() -> None:
    async def inventory(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=request.headers["X-Correlation-Id"])

    token = correlation_id.set("abc")
    try:
        assert call(inventory) == "abc"
    finally:
        correlation_id.reset(token)

    # Without a current request there is still an id to search for in the logs.
    assert len(call(inventory)) == 36


def test_a_slow_service_is_unavailable() -> None:
    async def inventory(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(5)
        return httpx.Response(200)

    with pytest.raises(ServiceUnavailableError, match="no answer in 0.05 s"):
        call(inventory, timeout=0.05)


def test_a_stopped_service_is_unavailable() -> None:
    async def inventory(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    with pytest.raises(ServiceUnavailableError, match="connection refused"):
        call(inventory)


def test_a_5xx_answer_is_unavailable() -> None:
    async def inventory(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="oops")

    with pytest.raises(ServiceUnavailableError, match="answered 500"):
        call(inventory)


def test_a_4xx_answer_keeps_the_error_and_its_details() -> None:
    details = {"unavailable_seat_ids": ["a"]}

    async def inventory(request: httpx.Request) -> httpx.Response:
        body = {"error": "seats_unavailable", "message": "Taken.", "details": details}
        return httpx.Response(409, json=body)

    with pytest.raises(ServiceError) as caught:
        call(inventory)

    assert caught.value.status == 409
    assert caught.value.error == "seats_unavailable"
    assert caught.value.details == details


def test_a_4xx_answer_in_another_format_does_not_crash() -> None:
    async def inventory(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, text="<html>not found</html>")

    with pytest.raises(ServiceError) as caught:
        call(inventory)

    assert caught.value.error == "unexpected_response"
