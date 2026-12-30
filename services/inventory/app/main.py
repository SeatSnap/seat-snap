import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from seatsnap_common.correlation import CorrelationIdMiddleware
from seatsnap_common.errors import register_error_handlers
from seatsnap_common.health import health_router
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api import holds, seats
from app.domain.expiry_job import run_expiry_job
from app.settings import Settings

SERVICE = "inventory"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = Settings()
    engine = create_async_engine(settings.database_url, connect_args={"options": "-c timezone=UTC"})
    app.state.sessions = async_sessionmaker(engine, expire_on_commit=False)
    expiry_job = asyncio.create_task(run_expiry_job(app.state.sessions))
    yield
    expiry_job.cancel()
    await engine.dispose()


app = FastAPI(title=f"SeatSnap {SERVICE}", lifespan=lifespan)
app.add_middleware(CorrelationIdMiddleware)
register_error_handlers(app)
app.include_router(health_router(SERVICE))
app.include_router(seats.router)
app.include_router(holds.router)
