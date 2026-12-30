"""How one SeatSnap service calls another one.

    inventory = ServiceClient("inventory", "http://inventory:8000")
    hold = await inventory.request("POST", "/holds", json={...})

The caller has to deal with only two problems:
- ServiceUnavailableError: no useful answer (too slow, down, or a 5xx). Trying again may help.
- ServiceError: the service understood us and said no, e.g. 409 seats_unavailable.
"""

import asyncio
from typing import Any
from uuid import uuid4

import httpx

from seatsnap_common.correlation import CORRELATION_ID_HEADER, correlation_id

DEFAULT_TIMEOUT_SECONDS = 2.0


class ServiceUnavailableError(Exception):
    def __init__(self, service: str, reason: str) -> None:
        super().__init__(f"{service} is unavailable: {reason}")
        self.service = service


class ServiceError(Exception):
    """A 4xx answer, in the error format from docs/design/contracts.md."""

    def __init__(self, status: int, error: str, message: str, details: Any = None) -> None:
        super().__init__(f"{status} {error}: {message}")
        self.status = status
        self.error = error
        self.message = message
        self.details = details


class ServiceClient:
    """Create one per service at startup and share it: it reuses connections."""

    def __init__(
        self,
        service: str,
        base_url: str,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        transport: httpx.AsyncBaseTransport | None = None,  # tests use a fake one
    ) -> None:
        self._service = service
        self._timeout = timeout
        self._http = httpx.AsyncClient(base_url=base_url, timeout=timeout, transport=transport)

    async def close(self) -> None:
        await self._http.aclose()

    async def request(self, method: str, path: str, json: Any = None) -> Any:
        """Send a request and return the JSON answer. It never retries by itself."""
        headers = {CORRELATION_ID_HEADER: correlation_id.get() or str(uuid4())}
        try:
            # httpx limits each step (connect, read, ...) separately. This limits the total.
            async with asyncio.timeout(self._timeout):
                response = await self._http.request(method, path, json=json, headers=headers)
        except (TimeoutError, httpx.TimeoutException) as exc:
            raise ServiceUnavailableError(self._service, f"no answer in {self._timeout} s") from exc
        except httpx.TransportError as exc:
            raise ServiceUnavailableError(self._service, str(exc)) from exc

        if response.status_code >= 500:
            raise ServiceUnavailableError(self._service, f"answered {response.status_code}")
        if response.is_error:
            raise _to_service_error(response)
        return response.json() if response.content else None


def _to_service_error(response: httpx.Response) -> ServiceError:
    try:
        body = response.json()
        return ServiceError(
            response.status_code, body["error"], body["message"], body.get("details")
        )
    except (ValueError, KeyError, TypeError):
        # Not our error format, for example an answer from a proxy.
        return ServiceError(response.status_code, "unexpected_response", response.text[:200])
