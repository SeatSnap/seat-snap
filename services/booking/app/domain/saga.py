"""The saga: what happens to a booking after its seats are held.

No service can change the data of another one, so a purchase is a chain of steps. Booking sends a
command, waits for the answer, and decides what comes next. If a step fails, the earlier steps
are undone: the money is refunded and the seats are released.

This file only decides. It does not use the database or Kafka, which makes it easy to read next to
the table in docs/design/contracts.md section 6, and easy to test completely.
"""

from dataclasses import dataclass, field
from enum import StrEnum

from app.db.models import BookingStatus as S


class Step(StrEnum):
    """The steps the user sees, in order."""

    SEATS_HELD = "seats_held"
    PAYMENT = "payment"
    SEATS_CONFIRMED = "seats_confirmed"
    TICKET_ISSUED = "ticket_issued"


class StepStatus(StrEnum):
    PENDING = "pending"
    DONE = "done"
    FAILED = "failed"
    COMPENSATED = "compensated"


# Not a message, but the request POST /bookings/{id}/pay.
PAY = "pay"


@dataclass(frozen=True)
class Decision:
    status: S
    commands: tuple[str, ...] = ()
    steps: dict[Step, StepStatus] = field(default_factory=dict)
    # The answers that must arrive before a failed booking is completely undone.
    waiting_for: frozenset[str] = frozenset()


DONE, FAILED, COMPENSATED = StepStatus.DONE, StepStatus.FAILED, StepStatus.COMPENSATED

_DECISIONS: dict[tuple[S, str], Decision] = {
    (S.SEATS_HELD, PAY): Decision(S.PAYMENT_REQUESTED, ("payments.authorize",)),
    (S.SEATS_HELD, "hold.expired"): Decision(S.CANCELLED, steps={Step.SEATS_HELD: COMPENSATED}),
    # Inventory held the seats, its answer got lost, and the user did not try again.
    (S.PENDING, "hold.expired"): Decision(S.CANCELLED, steps={Step.SEATS_HELD: COMPENSATED}),
    (S.PAYMENT_REQUESTED, "payment.authorized"): Decision(
        S.PAID, ("inventory.confirm",), {Step.PAYMENT: DONE}
    ),
    (S.PAYMENT_REQUESTED, "payment.declined"): Decision(
        S.COMPENSATING,
        ("inventory.release",),
        {Step.PAYMENT: FAILED},
        waiting_for=frozenset({"seats.released"}),
    ),
    (S.PAID, "seats.confirmed"): Decision(
        S.SEATS_CONFIRMED, ("tickets.issue",), {Step.SEATS_CONFIRMED: DONE}
    ),
    # The hold expired while the payment was running. Inventory releases the seats by itself.
    (S.PAID, "seats.confirm_failed"): Decision(
        S.COMPENSATING,
        ("payments.refund",),
        {Step.SEATS_HELD: COMPENSATED, Step.SEATS_CONFIRMED: FAILED},
        waiting_for=frozenset({"payment.refunded"}),
    ),
    (S.SEATS_CONFIRMED, "ticket.issued"): Decision(S.CONFIRMED, steps={Step.TICKET_ISSUED: DONE}),
    (S.SEATS_CONFIRMED, "ticket.failed"): Decision(
        S.COMPENSATING,
        ("payments.refund", "inventory.release"),
        {Step.TICKET_ISSUED: FAILED},
        waiting_for=frozenset({"payment.refunded", "seats.released"}),
    ),
}

# Which finished steps are undone once an answer arrives.
_UNDONE_BY = {
    "payment.refunded": (Step.PAYMENT,),
    "seats.released": (Step.SEATS_HELD, Step.SEATS_CONFIRMED),
}


def decide(
    status: S, input: str, waiting_for: frozenset[str], finished: frozenset[Step]
) -> Decision | None:
    """What to do when input (a message type, or PAY) arrives. None means: ignore it.

    finished: the steps that are done so far.
    """
    if status != S.COMPENSATING:
        return _DECISIONS.get((status, input))

    if input not in waiting_for:
        return None
    still_waiting = waiting_for - {input}
    return Decision(
        S.COMPENSATING if still_waiting else S.CANCELLED,
        steps={step: COMPENSATED for step in _UNDONE_BY[input] if step in finished},
        waiting_for=still_waiting,
    )
