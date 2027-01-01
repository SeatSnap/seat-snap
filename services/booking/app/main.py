import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from seatsnap_common.correlation import CorrelationIdMiddleware
from seatsnap_common.errors import register_error_handlers
from seatsnap_common.health import health_router
from seatsnap_common.http import ServiceClient
from seatsnap_common.messaging.outbox import OutboxRelay
from seatsnap_common.messaging.producer import KafkaProducer
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api import bookings
from app.db.models import OutboxRow
from app.settings import Settings

SERVICE = "booking"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = Settings()
    engine = create_async_engine(settings.database_url, connect_args={"options": "-c timezone=UTC"})
    app.state.sessions = async_sessionmaker(engine, expire_on_commit=False)
    app.state.inventory = ServiceClient("inventory", settings.inventory_url)
    producer = KafkaProducer(settings.kafka_bootstrap)
    relay = asyncio.create_task(OutboxRelay(app.state.sessions, OutboxRow, producer).run())
    yield
    relay.cancel()
    with suppress(asyncio.CancelledError):
        await relay
    await producer.close()
    await app.state.inventory.close()
    await engine.dispose()


app = FastAPI(title=f"SeatSnap {SERVICE}", lifespan=lifespan)
app.add_middleware(CorrelationIdMiddleware)
register_error_handlers(app)
app.include_router(health_router(SERVICE))
app.include_router(bookings.router)
