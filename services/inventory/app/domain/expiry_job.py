import asyncio
import logging

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain.holds import expire_holds

INTERVAL_SECONDS = 10

logger = logging.getLogger(__name__)


async def run_expiry_job(sessions: async_sessionmaker[AsyncSession]) -> None:
    """Release expired holds every few seconds, for as long as the service runs."""
    while True:
        await asyncio.sleep(INTERVAL_SECONDS)
        try:
            async with sessions.begin() as session:
                await expire_holds(session)
        except Exception:
            # For example the database is restarting. Log it and try again next time.
            logger.exception("could not expire holds")
