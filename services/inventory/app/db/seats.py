from collections.abc import Sequence
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import EventSale, Seat


async def get_event_sale(session: AsyncSession, event_id: UUID) -> EventSale | None:
    return await session.get(EventSale, event_id)


async def list_seats(session: AsyncSession, event_id: UUID) -> Sequence[Seat]:
    query = (
        select(Seat).where(Seat.event_id == event_id).order_by(Seat.section, Seat.row, Seat.number)
    )
    return (await session.scalars(query)).all()


async def upsert_event_sale(session: AsyncSession, event_id: UUID, on_sale_at: datetime) -> None:
    statement = insert(EventSale).values(event_id=event_id, on_sale_at=on_sale_at)
    await session.execute(
        statement.on_conflict_do_update(
            index_elements=[EventSale.event_id], set_={"on_sale_at": on_sale_at}
        )
    )


async def add_missing_seats(
    session: AsyncSession, event_id: UUID, seats: list[dict[str, Any]]
) -> bool:
    """Insert the seats that do not exist yet; existing ones are left unchanged.

    Returns False if a seat could not be added: its id appears twice or belongs to another
    event, or its position is already taken by a seat with a different id.
    """
    rows = [{**seat, "event_id": event_id} for seat in seats]
    await session.execute(insert(Seat).on_conflict_do_nothing(), rows)

    ids = [seat["id"] for seat in seats]
    found = await session.scalar(
        select(func.count()).where(Seat.event_id == event_id, Seat.id.in_(ids))
    )
    return found == len(ids)
