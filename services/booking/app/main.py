from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from seatsnap_common.correlation import CorrelationIdMiddleware
from seatsnap_common.errors import register_error_handlers
from seatsnap_common.health import health_router
from seatsnap_common.http import ServiceClient
from seatsnap_common.messaging.background import running
from seatsnap_common.messaging.consumer import KafkaConsumer
from seatsnap_common.messaging.dlq import dlq_router
from seatsnap_common.messaging.inbox import Inbox
from seatsnap_common.messaging.outbox import OutboxRelay
from seatsnap_common.messaging.producer import KafkaProducer
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api import bookings
from app.db.models import MESSAGE_TABLES, OutboxRow
from app.domain import purchase
from app.domain.changes import BookingChanges
from app.settings import Settings

SERVICE = "booking"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = Settings()
    engine = create_async_engine(settings.database_url, connect_args={"options": "-c timezone=UTC"})
    sessions = app.state.sessions = async_sessionmaker(engine, expire_on_commit=False)
    app.state.inventory = ServiceClient("inventory", settings.inventory_url)

    plain_url = engine.url.set(drivername="postgresql").render_as_string(hide_password=False)
    changes = app.state.changes = BookingChanges(plain_url)

    inbox = Inbox(sessions, MESSAGE_TABLES, purchase.handlers())
    consumer = KafkaConsumer(settings.kafka_bootstrap, SERVICE, purchase.TOPICS, inbox)
    producer = KafkaProducer(settings.kafka_bootstrap)
    relay = OutboxRelay(sessions, OutboxRow, producer)
    async with running(consumer.run(), relay.run(), changes.run()):
        yield
    await producer.close()
    await app.state.inventory.close()
    await engine.dispose()


app = FastAPI(title=f"SeatSnap {SERVICE}", lifespan=lifespan)
app.add_middleware(CorrelationIdMiddleware)
register_error_handlers(app)
app.include_router(health_router(SERVICE))
app.include_router(bookings.router)
app.include_router(dlq_router(MESSAGE_TABLES))
