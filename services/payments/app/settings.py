from pydantic import Field
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Configuration, read from environment variables with the same names in capitals."""

    database_url: str
    kafka_bootstrap: str = "redpanda:9092"
    # Only for experiments, see POST /admin/chaos.
    payment_delay_ms: int = Field(default=0, ge=0, le=30_000)
    payment_failure_rate: float = Field(default=0, ge=0, le=1)
