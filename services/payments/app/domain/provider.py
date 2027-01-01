import asyncio
import random

DECLINED_CARD = "0002"


class ProviderError(Exception):
    """The provider did not answer. It is unknown to us why, so the message is tried again."""


class MockProvider:
    """Stands in for a real payment company. It can be made slow or unreliable on purpose."""

    def __init__(self, delay_ms: float, failure_rate: float) -> None:
        self.delay_ms = delay_ms
        self.failure_rate = failure_rate

    async def authorize(self, card_last4: str) -> bool:
        """Returns False if the card is declined."""
        await self._misbehave()
        return card_last4 != DECLINED_CARD

    async def refund(self) -> None:
        await self._misbehave()

    async def _misbehave(self) -> None:
        await asyncio.sleep(self.delay_ms / 1000)
        if random.random() < self.failure_rate:
            raise ProviderError("simulated failure of the payment provider")
