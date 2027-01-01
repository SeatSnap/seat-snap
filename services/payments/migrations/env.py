"""Alembic entry point. The database comes from DATABASE_URL, like in the service."""

from alembic import context
from sqlalchemy import create_engine

from app.db.models import Base
from app.settings import Settings

engine = create_engine(Settings().database_url)
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
