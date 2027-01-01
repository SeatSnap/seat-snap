"""The decisions of the saga, without a database or Kafka."""

from itertools import product

import pytest

from app.db.models import BookingStatus as S
from app.domain.purchase import MESSAGE_TYPES
from app.domain.saga import PAY, Step, StepStatus, decide

INPUTS = [PAY, *MESSAGE_TYPES]

# The table in docs/design/contracts.md section 6, without COMPENSATING.
EXPECTED = {
    (S.PENDING, "hold.expired"): (S.CANCELLED, []),
    (S.SEATS_HELD, PAY): (S.PAYMENT_REQUESTED, ["payments.authorize"]),
    (S.SEATS_HELD, "hold.expired"): (S.CANCELLED, []),
    (S.PAYMENT_REQUESTED, "payment.authorized"): (S.PAID, ["inventory.confirm"]),
    (S.PAYMENT_REQUESTED, "payment.declined"): (S.COMPENSATING, ["inventory.release"]),
    (S.PAID, "seats.confirmed"): (S.SEATS_CONFIRMED, ["tickets.issue"]),
    (S.PAID, "seats.confirm_failed"): (S.COMPENSATING, ["payments.refund"]),
    (S.SEATS_CONFIRMED, "ticket.issued"): (S.CONFIRMED, []),
    (S.SEATS_CONFIRMED, "ticket.failed"): (
        S.COMPENSATING,
        ["payments.refund", "inventory.release"],
    ),
}


@pytest.mark.parametrize(
    ("status", "input"), list(product([status for status in S if status != S.COMPENSATING], INPUTS))
)
def test_every_combination(status: S, input: str) -> None:
    decision = decide(status, input, waiting_for=frozenset(), finished=frozenset())

    if (status, input) in EXPECTED:
        assert decision is not None
        assert (decision.status, list(decision.commands)) == EXPECTED[status, input]
    else:
        assert decision is None, "anything else must be ignored"


def test_every_possible_purchase_ends_well() -> None:
    """Try every input in every situation a booking can get into, in any order."""
    start = (S.SEATS_HELD, frozenset[str](), ((Step.SEATS_HELD, StepStatus.DONE),))
    found = {start}
    to_visit = [start]
    while to_visit:
        status, waiting_for, entries = to_visit.pop()
        steps = dict(entries)
        finished = frozenset(step for step, state in entries if state == StepStatus.DONE)

        if status == S.CONFIRMED:
            assert finished == set(Step), "success needs every step"
        if status == S.CANCELLED:
            assert not finished, "nothing may stay paid or reserved after a cancellation"

        following = []
        for input in INPUTS:
            decision = decide(status, input, waiting_for, finished)
            if decision is not None:
                assert bool(decision.waiting_for) == (decision.status == S.COMPENSATING)
                new_steps = tuple(sorted({**steps, **decision.steps}.items()))
                following.append((decision.status, decision.waiting_for, new_steps))
        assert bool(following) == (status not in (S.CONFIRMED, S.CANCELLED)), "stuck or not final"
        to_visit += set(following) - found
        found |= set(following)

    assert {status for status, _, _ in found} == set(S) - {S.PENDING}
