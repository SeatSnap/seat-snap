from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Configuration, read from environment variables with the same names in capitals."""

    database_url: str
    inventory_url: str = "http://inventory:8000"
    kafka_bootstrap: str = "redpanda:9092"
