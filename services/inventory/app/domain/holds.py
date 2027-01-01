"""Holding, confirming and releasing seats.

Every function runs inside a transaction opened by its caller. Raising an ApiError
rolls that transaction back, so a request changes everything or nothing.
"""

from collections.abc import Sequence
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from seatsnap_common.errors import ApiError
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import EventSale, Hold, HoldStatus, Seat, SeatStatus
from app.domain import messages

HOLD_DURATION = timedelta(minutes=5)


async def create_hold(
    session: AsyncSession, booking_id: UUID, event_id: UUID, user_id: UUID, seat_ids: list[UUID]
) -> Hold:
    """Hold all requested seats, or none."""
    now = await _database_time(session)
    await _check_on_sale(session, event_id, now)

    new_hold = (
        insert(Hold)
        .values(
            id=uuid4(),
            booking_id=booking_id,
            event_id=event_id,
            user_id=user_id,
            seat_ids=seat_ids,
            amount_cents=0,  # set below, once we know the seats
            expires_at=now + HOLD_DURATION,
        )
        .on_conflict_do_nothing(index_elements=[Hold.booking_id])
        .returning(Hold)
    )
    hold = await session.scalar(new_hold)
    if hold is None:
        return await _existing_hold(session, booking_id, event_id, user_id, seat_ids)

    taken = await _take_available_seats(session, hold.id, event_id, seat_ids)
    prices = {seat.id: seat.price_cents for seat in taken}
    unavailable = [str(seat_id) for seat_id in seat_ids if seat_id not in prices]
    if unavailable:
        raise ApiError(
            409,
            "seats_unavailable",
            "Some seats are no longer available.",
            {"unavailable_seat_ids": unavailable},
        )
    hold.amount_cents = sum(prices.values())
    messages.seats_changed(session, "seat.held", taken)
    return hold


async def _take_available_seats(
    session: AsyncSession, hold_id: UUID, event_id: UUID, seat_ids: list[UUID]
) -> Sequence[Seat]:
    """Mark the requested seats as HELD and return those we got.

    This is what prevents double selling. Checking and changing the status is ONE statement:
    if two requests want the same seat, PostgreSQL makes the second one wait for the first,
    then checks the status again and finds the seat is not AVAILABLE any more.
    """
    available = (
        select(Seat.id)
        .where(
            Seat.event_id == event_id,
            Seat.id.in_(seat_ids),
            Seat.status == SeatStatus.AVAILABLE,
        )
        # Everybody locks seats in the same order, so two requests can not deadlock.
        .order_by(Seat.id)
        .with_for_update()
    )
    return (
        await session.scalars(
            update(Seat)
            .where(Seat.id.in_(available))
            .values(status=SeatStatus.HELD, hold_id=hold_id, version=Seat.version + 1)
            .returning(Seat)
            .execution_options(synchronize_session=False)
        )
    ).all()


async def confirm_hold(session: AsyncSession, hold_id: UUID) -> Hold:
    """HELD -> SOLD. Repeating it changes nothing."""
    hold = await _lock_hold(session, hold_id)
    if hold.status == HoldStatus.CONFIRMED:
        return hold
    if hold.status == HoldStatus.RELEASED:
        raise _invalid_state(hold)
    if hold.status == HoldStatus.EXPIRED or hold.expires_at <= await _database_time(session):
        raise ApiError(409, "hold_expired", "This hold has expired.")

    sold = await session.scalars(
        update(Seat)
        .where(Seat.hold_id == hold.id)
        .values(status=SeatStatus.SOLD, version=Seat.version + 1)
        .returning(Seat)
        .execution_options(synchronize_session=False)
    )
    messages.seats_changed(session, "seat.sold", sold.all())
    hold.status = HoldStatus.CONFIRMED
    return hold


async def release_hold(session: AsyncSession, hold_id: UUID, *, also_sold: bool = False) -> Hold:
    """HELD -> AVAILABLE. Repeating it, or releasing an expired hold, changes nothing.

    also_sold: take back seats that are already SOLD, because their ticket could not be issued.
    """
    hold = await _lock_hold(session, hold_id)
    if hold.status == HoldStatus.CONFIRMED and not also_sold:
        raise _invalid_state(hold)
    if hold.status in (HoldStatus.ACTIVE, HoldStatus.CONFIRMED):
        was_sold = hold.status == HoldStatus.CONFIRMED
        reason = "ticket_failed" if was_sold else "payment_declined"
        await _make_seats_available(session, [hold.id], reason)
        hold.status = HoldStatus.RELEASED
    return hold


async def expire_holds(session: AsyncSession) -> int:
    """Release the seats of holds that ran out of time. Returns how many holds expired."""
    query = (
        select(Hold)
        .where(Hold.status == HoldStatus.ACTIVE, Hold.expires_at <= func.now())
        .limit(100)
        # Skip holds that a confirm, a release or another replica is working on right now.
        .with_for_update(skip_locked=True)
    )
    holds = (await session.scalars(query)).all()
    if holds:
        await _make_seats_available(session, [hold.id for hold in holds], "expired")
        for hold in holds:
            hold.status = HoldStatus.EXPIRED
            messages.hold_changed(session, "hold.expired", hold.booking_id, hold.id)
    return len(holds)


async def _database_time(session: AsyncSession) -> datetime:
    """The database clock, so that all replicas agree on what time it is."""
    return (await session.execute(select(func.now()))).scalar_one()


async def _check_on_sale(session: AsyncSession, event_id: UUID, now: datetime) -> None:
    sale = await session.get(EventSale, event_id)
    if sale is None:
        raise ApiError(404, "not_found", "This event does not exist.")
    if now < sale.on_sale_at:
        raise ApiError(
            409,
            "not_on_sale",
            "Tickets for this event are not on sale yet.",
            {"on_sale_at": sale.on_sale_at.isoformat().replace("+00:00", "Z")},
        )


async def _existing_hold(
    session: AsyncSession, booking_id: UUID, event_id: UUID, user_id: UUID, seat_ids: list[UUID]
) -> Hold:
    """The hold this booking already has, if the request is really the same one."""
    hold = (await session.scalars(select(Hold).where(Hold.booking_id == booking_id))).one()
    same_request = (hold.event_id, hold.user_id, set(hold.seat_ids)) == (
        event_id,
        user_id,
        set(seat_ids),
    )
    if not same_request:
        raise ApiError(
            422, "idempotency_key_reused", "This booking already has a hold for other seats."
        )
    return hold


async def _lock_hold(session: AsyncSession, hold_id: UUID) -> Hold:
    """Load the hold and lock it, so confirm, release and expiry happen one at a time."""
    hold = await session.scalar(select(Hold).where(Hold.id == hold_id).with_for_update())
    if hold is None:
        raise ApiError(404, "not_found", "This hold does not exist.")
    return hold


async def _make_seats_available(session: AsyncSession, hold_ids: list[UUID], reason: str) -> None:
    released = await session.scalars(
        update(Seat)
        .where(Seat.hold_id.in_(hold_ids))
        .values(status=SeatStatus.AVAILABLE, hold_id=None, version=Seat.version + 1)
        .returning(Seat)
        .execution_options(synchronize_session=False)
    )
    messages.seats_changed(session, "seat.released", released.all(), reason=reason)


def _invalid_state(hold: Hold) -> ApiError:
    return ApiError(
        409,
        "invalid_state",
        f"This is not possible for a hold that is {hold.status}.",
        {"status": hold.status},
    )
