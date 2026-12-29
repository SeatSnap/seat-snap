from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Configuration, read from environment variables (DATABASE_URL)."""

    database_url: str
