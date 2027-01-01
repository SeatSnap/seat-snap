import logging
from typing import Any
from uuid import UUID

from pydantic import BaseModel
from seatsnap_common.messaging.inbox import Handler
from seatsnap_common.messaging.outbox import add_message
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import OutboxRow, Payment, PaymentStatus
from app.domain.provider import MockProvider

logger = logging.getLogger(__name__)


class AuthorizeCommand(BaseModel):
    booking_id: UUID
    amount_cents: int
    card_last4: str


class RefundCommand(BaseModel):
    booking_id: UUID


class PaymentHandlers:
    """What to do with each message on cmd.payments. Answers go to evt.payments."""

    def __init__(self, provider: MockProvider) -> None:
        self._provider = provider

    def by_type(self) -> dict[str, Handler]:
        return {"payments.authorize": self.authorize, "payments.refund": self.refund}

    async def authorize(self, session: AsyncSession, payload: dict[str, Any]) -> None:
        """Charge a booking, at most once.

        The inbox already skips a message that arrives twice. This also covers a second message
        for the same booking: it gets the first answer again, and the card is not charged.
        """
        command = AuthorizeCommand.model_validate(payload)
        payment = await _find(session, command.booking_id)
        if payment is None:
            accepted = await self._provider.authorize(command.card_last4)
            payment = Payment(
                booking_id=command.booking_id,
                amount_cents=command.amount_cents,
                status=PaymentStatus.AUTHORIZED if accepted else PaymentStatus.DECLINED,
            )
            session.add(payment)
            # If another replica charged the booking meanwhile, this fails on the unique
            # booking_id. The message is then tried again and finds the other payment.
            await session.flush()

        if payment.status == PaymentStatus.AUTHORIZED:
            _reply(session, payment, "payment.authorized", {"payment_id": payment.id})
        elif payment.status == PaymentStatus.DECLINED:
            _reply(session, payment, "payment.declined", {"reason": "card_declined"})
        else:
            logger.warning("booking %s is already refunded, not charging it", payment.booking_id)

    async def refund(self, session: AsyncSession, payload: dict[str, Any]) -> None:
        command = RefundCommand.model_validate(payload)
        payment = await _find(session, command.booking_id)
        if payment is None or payment.status == PaymentStatus.DECLINED:
            # Should never happen, so a person has to look at it: it ends in the dead letters.
            raise ValueError(f"booking {command.booking_id} has no payment to refund")
        if payment.status == PaymentStatus.AUTHORIZED:
            await self._provider.refund()
            payment.status = PaymentStatus.REFUNDED
        _reply(session, payment, "payment.refunded", {"payment_id": payment.id})


async def _find(session: AsyncSession, booking_id: UUID) -> Payment | None:
    # Locked, so two messages for the same booking can not change it at the same time.
    payment: Payment | None = await session.scalar(
        select(Payment).where(Payment.booking_id == booking_id).with_for_update()
    )
    return payment


def _reply(session: AsyncSession, payment: Payment, type: str, details: dict[str, Any]) -> None:
    payload = {"booking_id": payment.booking_id, **details}
    add_message(session, OutboxRow, "evt.payments", type, key=payment.booking_id, payload=payload)
