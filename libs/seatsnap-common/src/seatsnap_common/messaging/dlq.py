"""Look at the messages a service could not handle, and send them again.

These endpoints are internal: the gateway does not expose /admin (decision D5).
"""

import json
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Path, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select

from seatsnap_common.errors import ApiError, ErrorResponse
from seatsnap_common.messaging.inbox import Tables
from seatsnap_common.messaging.outbox import add_row

MAX_LISTED = 100


class DeadLetter(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    topic: str
    key: str
    value: str
    error: str
    failed_at: datetime
    redriven_at: datetime | None


def dlq_router(tables: Tables) -> APIRouter:
    """The service must keep its session factory in app.state.sessions."""
    router = APIRouter(prefix="/admin/dlq", tags=["admin"])
    dead_letters = tables.dead_letters

    @router.get("")
    async def list_dead_letters(request: Request) -> list[DeadLetter]:
        """The newest messages that could not be handled."""
        async with request.app.state.sessions() as session:
            rows = await session.scalars(
                select(dead_letters).order_by(dead_letters.id.desc()).limit(MAX_LISTED)
            )
            return [DeadLetter.model_validate(row) for row in rows]

    @router.post(
        "/{id}/redrive",
        status_code=202,
        responses={code: {"model": ErrorResponse} for code in (404, 409, 422)},
    )
    async def redrive(id: Annotated[int, Path(ge=1, lt=2**63)], request: Request) -> DeadLetter:
        """Send the message to its topic again, for example after a bug was fixed.

        It keeps its message_id, so services that already handled it skip it.
        """
        async with request.app.state.sessions.begin() as session:
            row = await session.get(dead_letters, id, with_for_update=True)
            if row is None:
                raise ApiError(404, "not_found", "This message does not exist.")
            if row.redriven_at is not None:
                raise ApiError(409, "invalid_state", "This message was already sent again.")
            message = _parse(row.value)
            row.redriven_at = await session.scalar(select(func.now()))
            add_row(session, tables.outbox, row.topic, row.key, message)
            return DeadLetter.model_validate(row)

    return router


def _parse(value: str) -> dict[str, object]:
    try:
        message = json.loads(value)
    except ValueError:
        message = None
    if not isinstance(message, dict):
        raise ApiError(409, "invalid_state", "This message is not readable, it would fail again.")
    return message
