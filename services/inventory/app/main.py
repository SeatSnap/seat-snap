from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from seatsnap_common.correlation import CorrelationIdMiddleware
from seatsnap_common.errors import register_error_handlers
from seatsnap_common.health import health_router
from seatsnap_common.messaging.background import running
from seatsnap_common.messaging.consumer import KafkaConsumer
from seatsnap_common.messaging.dlq import dlq_router
from seatsnap_common.messaging.inbox import Inbox
from seatsnap_common.messaging.outbox import OutboxRelay
from seatsnap_common.messaging.producer import KafkaProducer
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api import holds, seats
from app.db.models import MESSAGE_TABLES, OutboxRow
from app.domain.commands import HANDLERS
from app.domain.expiry_job import run_expiry_job
from app.settings import Settings

SERVICE = "inventory"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = Settings()
    engine = create_async_engine(settings.database_url, connect_args={"options": "-c timezone=UTC"})
    sessions = app.state.sessions = async_sessionmaker(engine, expire_on_commit=False)

    inbox = Inbox(sessions, MESSAGE_TABLES, HANDLERS)
    consumer = KafkaConsumer(settings.kafka_bootstrap, SERVICE, ["cmd.inventory"], inbox)
    producer = KafkaProducer(settings.kafka_bootstrap)
    relay = OutboxRelay(sessions, OutboxRow, producer)
    async with running(run_expiry_job(sessions), consumer.run(), relay.run()):
        yield
    await producer.close()
    await engine.dispose()


app = FastAPI(title=f"SeatSnap {SERVICE}", lifespan=lifespan)
app.add_middleware(CorrelationIdMiddleware)
register_error_handlers(app)
app.include_router(health_router(SERVICE))
app.include_router(seats.router)
app.include_router(holds.router)
app.include_router(dlq_router(MESSAGE_TABLES))
