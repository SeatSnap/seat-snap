# Failure Analysis & Consistency

## 1. Failure Analysis by Call

| Call | On timeout | On duplicate delivery | On partial failure | Mitigation |
|---|---|---|---|---|
| `gateway → events` | Return `504 Gateway Timeout` with `X-Correlation-Id` to the frontend. | Read-only (`GET`); completely safe to retry with no side effects. | Return `503 Service Unavailable` with correlation ID if `events` is down; cached data may be served when Valkey is available (Week 2). | Explicit 2 s `httpx` timeout on `gateway`, uniform error JSON, Valkey cache fallback for hot reads. |
| `gateway → booking` | Return `504` with `X-Correlation-Id`; client can poll `GET /api/bookings/{id}` to check state. | Client sends an `Idempotency-Key` header; `booking` checks `idempotency_keys` and returns the stored response instead of creating a second booking. | Request may have succeeded inside `booking` even if the response was lost; retrying with the same `Idempotency-Key` resolves the state safely. | 2 s upstream timeout + mandatory `Idempotency-Key` header persisted in Postgres. |
| `booking → inventory` (hold) | Abort booking flow and return `503` with `X-Correlation-Id`; do not proceed to payment. | Hold is keyed by `booking_id` / `Idempotency-Key`; duplicate requests return the existing hold instead of double-holding. | Single DB transaction updates `seats` and checks returned row count equals `len(seat_ids)`; on mismatch, the entire transaction rolls back and returns `409 Conflict`. | Atomic conditional `UPDATE` (`WHERE status='AVAILABLE'`), 2 s timeout, and automatic 5-minute hold expiry (`hold_expires_at`). |
| `booking → payments` (command, async) | Booking remains in `PAYMENT_REQUESTED` until a reply arrives or the hold/payment timeout expires. | Message carries a unique `payment_id` / `booking_id`; `payments` uses an inbox table / unique constraint to ignore duplicate commands and avoid double charging. | Message could be lost if DB commit succeeds and broker publish fails (Week 1 direct publish) → solved in Week 2 with the transactional outbox pattern. | At-least-once delivery via Redpanda + transactional outbox (W2) + idempotent consumer (inbox table) + timeout sweeper. |
| `payments → booking` (reply, async) | Saga stays in `PAYMENT_REQUESTED`; a background timeout check eventually triggers compensation if no reply arrives. | `booking` checks current saga state (and inbox table); duplicate `PaymentSucceeded` / `PaymentFailed` replies are ignored once transitioned. | If `PaymentFailed` arrives after partial work, `booking` enters `COMPENSATING` and calls `inventory` to release the held seats. | Strict saga state machine + inbox deduplication + compensating `POST /holds/{id}/release` call. |
| `tickets → booking` (reply, async) | Booking stays in `PAID` until ticket issuance is retried and completes. | `tickets` enforces a unique constraint on `(booking_id, seat_id)` so retries never mint duplicate tickets; `booking` ignores duplicate `TicketIssued` replies. | Payment succeeded, so the user is not lost—failed ticket commands are retried and routed to a Dead Letter Queue (DLQ) for inspection/replay. | Idempotent ticket creation (unique DB constraint) + outbox retries + DLQ alerting. |
| `events ← inventory` (seat messages, async) | Seat-map read model and search index lag briefly behind the source of truth in `inventory`. | Consumer compares event version/sequence numbers (or overwrites with the latest status) so duplicate messages produce the same end state. | Some updates missed during a broker outage leave the read model temporarily stale; `inventory` still rejects invalid holds with `409` at checkout. | Outbox publishing from `inventory` (W2) + periodic reconciliation/reindex of OpenSearch and Valkey. |

---

## 2. Consistency per Data Item

| Consistency | Data Items | Reasoning |
|---|---|---|
| **Strong** | Seat status in `inventory` (`AVAILABLE` / `HELD` / `SOLD`), the payment record in `payments`, ticket uniqueness in `tickets` | Two users can never buy the same seat, a booking must never be charged twice, and each paid seat maps to exactly one ticket. These invariants are enforced inside single-service Postgres transactions and unique constraints. |
| **Eventual** | Seat-map read model, search index (OpenSearch), Valkey cache, "My Tickets" list | Read-heavy views can tolerate brief propagation lag (typically milliseconds to a few seconds) in exchange for lower latency, higher read throughput, and decoupling from transactional locks. Authoritative checks always happen in `inventory` at hold time. |

---

## 3. CAP Classification per Store (During a Network Partition)

| Data Store | CAP Choice | Behaviour During a Partition / Outage |
|---|---|---|
| **Postgres** (single node) | **CP** | Favors consistency over availability; if the node is unreachable, writes and reads fail rather than returning conflicting or split-brain data. |
| **Redpanda** (single node) | **CP** | Favors consistency; unavailable for producing/consuming when down (no messages are committed until it recovers). |
| **Valkey** (cache) | **AP** | Favors availability and low latency; can serve slightly stale cached data while read models catch up, and misses fall back to Postgres/services. |
| **OpenSearch** (single node) | **AP** (for reads) | Prioritizes serving search queries even if recent catalog or seat-status updates are delayed; index writes lag until recovered. |