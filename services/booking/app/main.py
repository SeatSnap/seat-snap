from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from seatsnap_common.correlation import CorrelationIdMiddleware
from seatsnap_common.errors import register_error_handlers
from seatsnap_common.health import health_router
from seatsnap_common.http import ServiceClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api import bookings
from app.messaging import MessagePublisher
from app.settings import Settings

SERVICE = "booking"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = Settings()
    engine = create_async_engine(settings.database_url, connect_args={"options": "-c timezone=UTC"})
    app.state.sessions = async_sessionmaker(engine, expire_on_commit=False)
    app.state.inventory = ServiceClient("inventory", settings.inventory_url)
    app.state.publisher = MessagePublisher(settings.kafka_bootstrap)
    yield
    await app.state.publisher.close()
    await app.state.inventory.close()
    await engine.dispose()


app = FastAPI(title=f"SeatSnap {SERVICE}", lifespan=lifespan)
app.add_middleware(CorrelationIdMiddleware)
register_error_handlers(app)
app.include_router(health_router(SERVICE))
app.include_router(bookings.router)
