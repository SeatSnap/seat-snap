from typing import Annotated

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field
from seatsnap_common.errors import ErrorResponse

from app.domain.provider import MockProvider

router = APIRouter(prefix="/admin/chaos", tags=["admin"])


class Chaos(BaseModel):
    """How badly the simulated payment provider behaves."""

    model_config = ConfigDict(strict=True)  # a number, not a text like "0.5"

    delay_ms: Annotated[float, Field(ge=0, le=30_000)] = 0
    failure_rate: Annotated[float, Field(ge=0, le=1)] = 0


@router.post("", responses={422: {"model": ErrorResponse}})
async def set_chaos(chaos: Chaos, request: Request) -> Chaos:
    """Make payments slow or unreliable, for experiments. An empty object {} turns it off.

    It is not saved: a restart goes back to PAYMENT_DELAY_MS and PAYMENT_FAILURE_RATE.
    """
    provider: MockProvider = request.app.state.provider
    provider.delay_ms = chaos.delay_ms
    provider.failure_rate = chaos.failure_rate
    return chaos
