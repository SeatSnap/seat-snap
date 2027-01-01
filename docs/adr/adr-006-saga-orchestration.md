# ADR-006: Saga Orchestration Instead of Choreography

* **Status:** Proposed
* **Date:** 2027-01-01
* **Co-authors:** @TeoDoraA11 (PM), @mihneabrb (BE1)

## Context

A purchase changes data in four services: `booking`, `payments`, `inventory` and `tickets`. Each has its own database (ADR-005), so one transaction cannot cover them all. If a step fails, the earlier steps must be undone: refund the money and release the seats. We also have to show the user the progress of the purchase.

## Options Considered

1. **Distributed transaction (two-phase commit):** All databases commit together.
   * No intermediate states, but it locks seats across services, and one unavailable service blocks every purchase. Kafka does not take part in such a transaction.
2. **Choreography:** Each service listens to the events of the others and decides what to do next.
   * No central service, but the purchase flow is spread over four code bases. It is hard to see who must undo what, and no service knows the whole status.
3. **Orchestration:** `booking` sends commands, waits for the answers, and decides the next step.

## Decision

We will use **orchestration in `booking`**.

* All decisions are in one table in `services/booking/app/domain/saga.py`. It uses no database and no Kafka. A test tries every input in every state.
* The order is **hold → pay → confirm seats → issue ticket**. Seats are confirmed before the ticket is issued. Otherwise a hold could expire in between, leaving a valid ticket for a seat that is on sale again.
* After a failure the booking is `COMPENSATING` until every refund and release is confirmed, then `CANCELLED`.

## Consequences

* **Positive (+):**
  * The whole flow can be read, tested and changed in one place.
  * `booking` always knows the status, so it can show the progress live.
  * `payments`, `inventory` and `tickets` do not know about each other.
* **Negative (−):**
  * `booking` is needed for every step. If it stops, running purchases wait and continue after its restart.
  * Intermediate states are visible, for example paid but without a ticket yet. The UI shows success only for `CONFIRMED`.
  * If a service never answers, the booking stays in its current state. Commands that fail repeatedly end up in the dead letters, where a person has to look at them.
