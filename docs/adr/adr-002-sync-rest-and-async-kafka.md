# ADR-002: Sync REST + Async Kafka (Redpanda)

* **Status:** Accepted
* **Date:** 2026-12-30
* **Co-authors:** @TeoDoraA11 (PM), @mihneabrb (BE1), @ssebi02 (BE2)

## Context

Services in SeatSnap need to communicate both for immediate user actions (searching concerts, holding seats with instant feedback) and for multi-step background workflows (processing payment, issuing tickets, updating the seat-map read model and search index). We need a communication strategy that balances strong immediate consistency where required with loose coupling and resilience elsewhere.

## Options Considered

1. **Synchronous REST for all calls:** Every step from search to payment to ticket issuance happens over blocking HTTP calls.
   * Easy to reason about initially, but creates tight temporal coupling.
   * If `payments` or `tickets` is briefly slow or down, the entire checkout request fails or hangs.
2. **Asynchronous messaging for all calls:** Even seat holds and queries go through a message broker.
   * Maximum decoupling, but makes the UI and seat-hold conflict handling (`201` vs `409`) unnecessarily complex.
3. **Hybrid (Sync REST + Async Redpanda):** Use REST for immediate request/response flows and Redpanda (Kafka-compatible) for saga steps and event fanout.

## Decision

We will use a **hybrid communication model**:

* **Synchronous REST** (with explicit 2 s timeouts) for `frontend → gateway`, `gateway → events/booking/tickets`, and `booking → inventory` (atomic seat holds and releases).
* **Asynchronous messaging via Redpanda** for `booking ↔ payments`, `booking ↔ tickets`, and `inventory → events` (seat-status updates for the read model and search index).

## Consequences

* **Positive (+):**
  * Users get instant `201` or `409` feedback when attempting to hold seats.
  * Post-hold steps (payment, ticketing) and read-model updates are decoupled and resilient to transient downstream outages.
  * Clear `503`/`504` error handling with correlation IDs on synchronous paths.
* **Negative (−):**
  * Async consumers must handle at-least-once delivery using idempotency/inbox tables and a transactional outbox (added in Week 2).
  * Debugging distributed flows requires correlation IDs and distributed tracing.