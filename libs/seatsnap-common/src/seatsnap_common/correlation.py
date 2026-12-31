"""One id per user request, so its logs can be found in every service it passes through."""

from contextvars import ContextVar
from uuid import uuid4

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

CORRELATION_ID_HEADER = "X-Correlation-Id"

# The id of the request being handled right now. Each request has its own value.
correlation_id: ContextVar[str | None] = ContextVar("correlation_id", default=None)


class CorrelationIdMiddleware:
    """Use the caller's id, or create one, and return it in the response."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        received = Headers(scope=scope).get(CORRELATION_ID_HEADER, "")
        # Callers can send anything. Only a short, printable id may reach our logs.
        is_valid = 0 < len(received) <= 64 and received.isascii() and received.isprintable()
        current = received if is_valid else str(uuid4())

        async def send_with_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)[CORRELATION_ID_HEADER] = current
            await send(message)

        token = correlation_id.set(current)
        try:
            await self.app(scope, receive, send_with_id)
        finally:
            correlation_id.reset(token)
