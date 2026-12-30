from uuid import UUID

from fastapi import APIRouter
from seatsnap_common.errors import ErrorResponse

from app.api.schemas import HoldIn, HoldOut, HoldStatusOut
from app.db.models import HoldStatus
from app.db.session import Session
from app.domain import holds

router = APIRouter(
    prefix="/holds",
    tags=["holds"],
    responses={
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
)


@router.post("", status_code=201)
async def create_hold(body: HoldIn, session: Session) -> HoldOut:
    """Hold all requested seats for 5 minutes, or none. Safe to repeat for the same booking."""
    async with session.begin():
        hold = await holds.create_hold(
            session, body.booking_id, body.event_id, body.user_id, body.seat_ids
        )
    return HoldOut(hold_id=hold.id, expires_at=hold.expires_at, amount_cents=hold.amount_cents)


@router.post("/{hold_id}/confirm")
async def confirm_hold(hold_id: UUID, session: Session) -> HoldStatusOut:
    """The seats are paid for: mark them as SOLD."""
    async with session.begin():
        hold = await holds.confirm_hold(session, hold_id)
    return HoldStatusOut(hold_id=hold.id, status=HoldStatus(hold.status))


@router.post("/{hold_id}/release")
async def release_hold(hold_id: UUID, session: Session) -> HoldStatusOut:
    """Give the seats back."""
    async with session.begin():
        hold = await holds.release_hold(session, hold_id)
    return HoldStatusOut(hold_id=hold.id, status=HoldStatus(hold.status))
