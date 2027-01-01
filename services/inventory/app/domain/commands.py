"""The commands that booking sends on cmd.inventory. Every command gets an answer."""

from typing import Any
from uuid import UUID

from pydantic import BaseModel
from seatsnap_common.errors import ApiError
from seatsnap_common.messaging.inbox import Handler
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.holds import confirm_hold, release_hold
from app.domain.messages import hold_changed


class HoldCommand(BaseModel):
    booking_id: UUID
    hold_id: UUID


async def confirm(session: AsyncSession, payload: dict[str, Any]) -> None:
    command = HoldCommand.model_validate(payload)
    try:
        await confirm_hold(session, command.hold_id)
    except ApiError as exc:
        # Not an error of this service: booking has to know, so it can refund the user.
        answer, details = "seats.confirm_failed", {"reason": exc.error}
    else:
        answer, details = "seats.confirmed", {}
    hold_changed(session, answer, command.booking_id, command.hold_id, **details)


async def release(session: AsyncSession, payload: dict[str, Any]) -> None:
    command = HoldCommand.model_validate(payload)
    try:
        await release_hold(session, command.hold_id, also_sold=True)
    except ApiError as exc:
        if exc.status != 404:
            raise
        # There is no such hold, so nothing is held. That is what booking wants.
    hold_changed(session, "seats.released", command.booking_id, command.hold_id)


HANDLERS: dict[str, Handler] = {"inventory.confirm": confirm, "inventory.release": release}
