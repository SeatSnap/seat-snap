from contextvars import ContextVar

CORRELATION_ID_HEADER = "X-Correlation-Id"

# The id of the request being handled right now. Each request has its own value.
# The gateway creates the id; a middleware in each service should set it here.
correlation_id: ContextVar[str | None] = ContextVar("correlation_id", default=None)
