# Service contracts: inventory, booking, payments

Owner: BE1. Must be approved by BE2 and FE.
**W1** = implemented in week 1. **W2** = agreed now, implemented in week 2.

Once a service is implemented, its generated `contracts/<service>.json` is the source of truth for REST.
This file stays the source of truth for messages and for the saga.

## 1. Decisions to approve

These points differ from the role guides, or the guides leave them open.

| # | Decision | Why | Affects |
|---|---|---|---|
| D1 | Seats are confirmed **before** the ticket is issued | Otherwise a hold can expire between the two steps, leaving a valid ticket for a seat that is on sale again | BE2, FE |
| D2 | Booking-level messages use `booking_id` as Kafka key; `seat.*` messages use `seat_id` | With `event_id`, a whole flash sale lands on one partition | BE2 |
| D3 | `seat.*` messages carry the seat `version` | With several inventory replicas, messages can be published out of order. The read model ignores older versions | BE2 |
| D4 | Seat ids are the same in the events layout and in inventory. The seed generates them | The seat map joins layout and status by `seat_id` | BE2, PM |
| D5 | The gateway exposes only the endpoints marked "public" | Staging and prod are on the internet; `/admin/*` and `/holds` must not be | BE2 |
| D6 | Gateway timeout for `/bookings` is 3 s, booking → inventory is 2 s | With 2 s on both, the gateway gives up before booking can return its clear 503 | BE2 |
| D7 | FE sends only the last 4 card digits. `0002` is declined | No card number ever enters the system | FE |
| D8 | The live stream of a booking is read with `fetch`, not `EventSource` | `EventSource` cannot send headers: `X-User-Id` now, `Authorization` from week 4 | FE |

## 2. Conventions

- **Paths:** the browser calls `/api/...`. NGINX removes `/api`, so the gateway and services see `/bookings`, `/events`, and so on.
- **Ids** are UUIDs. **Money** is integer cents. **Times** are ISO-8601 UTC.
- **`X-Correlation-Id`:** accepted on every request, generated if missing, returned in every response, copied to every call and message.
- **User identity:** `X-User-Id: <uuid>` header until week 4, then the JWT. It is a placeholder and not secure.
- **`Idempotency-Key: <uuid>`** is required on every `POST` that creates or pays:
  - same key + same body → the original response, no second effect
  - same key + different body → `422 idempotency_key_reused`
  - a `503` is not stored, so the client retries with the **same** key
  - a rejected request (`404`, `409`) created nothing, so repeating it simply tries again

Every error has the same shape. Clients decide on `error`, never on `message`:

```json
{
  "error": "seats_unavailable",
  "message": "Some seats are no longer available.",
  "correlation_id": "7f3a1c1e-3b0e-4b57-9c52-0d3c0f6f1a11",
  "details": {"unavailable_seat_ids": ["5b0c6a52-6a0e-4c0e-8f43-6f2a4f0f7b01"]}
}
```

| Status | `error` | `details` |
|---|---|---|
| 404 | `not_found` | – |
| 409 | `seats_unavailable` | `unavailable_seat_ids` |
| 409 | `not_on_sale` | `on_sale_at` |
| 409 | `hold_expired` | – |
| 409 | `seat_conflict` | – |
| 409 | `invalid_state` | `status` |
| 422 | `validation_error` | `fields` |
| 422 | `idempotency_key_reused` | – |
| 503 | `inventory_unavailable` | – |

## 3. Inventory (internal only)

Seat status: `AVAILABLE`, `HELD`, `SOLD`. Hold status: `ACTIVE`, `CONFIRMED`, `RELEASED`, `EXPIRED`.

### `GET /events/{event_id}/seats` (W1), called by events

`200`, or `404 not_found`:

```json
{
  "event_id": "0d9f7f0e-52a4-4a53-8f0b-0a4a2f5f1c10",
  "on_sale_at": "2027-01-08T18:00:00Z",
  "seats": [
    {
      "seat_id": "5b0c6a52-6a0e-4c0e-8f43-6f2a4f0f7b01",
      "section": "A", "row": "3", "number": 12,
      "price_cents": 15000, "status": "AVAILABLE", "version": 1
    }
  ]
}
```

### `POST /holds` (W1), called by booking

Holds all requested seats or none. No `Idempotency-Key` header here: a booking can have only one hold, so `booking_id` is the key. Repeating the request returns the original hold; the same `booking_id` with other seats returns `422 idempotency_key_reused`.

```json
{
  "booking_id": "c1f7f2f4-9a55-4b0f-9a0e-6d1b8a7e2b33",
  "event_id": "0d9f7f0e-52a4-4a53-8f0b-0a4a2f5f1c10",
  "user_id": "a3e1b6c8-1d2f-4c3b-8a4d-5e6f7a8b9c0d",
  "seat_ids": ["5b0c6a52-6a0e-4c0e-8f43-6f2a4f0f7b01"]
}
```

`seat_ids`: 1 to 10, no duplicates. `201`:

```json
{
  "hold_id": "e2a9d1b7-7c1a-4e8e-b0e5-2f4c6d8e0a12",
  "expires_at": "2027-01-08T18:05:00Z",
  "amount_cents": 15000
}
```

Inventory calculates `amount_cents`; a price from the client is never trusted.
Errors: `404 not_found`, `409 seats_unavailable` (also for seats that do not belong to the event), `409 not_on_sale`, `422`.

### `POST /holds/{hold_id}/confirm` and `/release` (W1)

| Endpoint | Effect | `200` | Errors |
|---|---|---|---|
| `/confirm` | `HELD` → `SOLD`, only if the hold has not expired | `{"hold_id": "...", "status": "CONFIRMED"}` | `404`, `409 hold_expired`, `409 invalid_state` |
| `/release` | `HELD` → `AVAILABLE` | `{"hold_id": "...", "status": "RELEASED"}`, or `EXPIRED` if it had already expired | `404`, `409 invalid_state` |

Repeating either call gives the same result. From W2 the saga uses messages instead.

An expired hold is released by a background job, so a seat can stay `HELD` for up to about 10 s after `expires_at`.

### `PUT /admin/events/{event_id}/seats` (W1), called by the seed

Creates the event's `on_sale_at` and seats, using the seat ids from the body (D4). Running it again creates no duplicates and never changes existing seats. Returns `204`, or `409 seat_conflict` (nothing is saved) if a seat id or position already belongs to another seat.

```json
{
  "on_sale_at": "2027-01-08T18:00:00Z",
  "seats": [
    {
      "seat_id": "5b0c6a52-6a0e-4c0e-8f43-6f2a4f0f7b01",
      "section": "A", "row": "3", "number": 12, "price_cents": 15000
    }
  ]
}
```

## 4. Booking (public)

Status: `PENDING`, `SEATS_HELD`, `PAYMENT_REQUESTED`, `PAID`, `SEATS_CONFIRMED`, `CONFIRMED`, `COMPENSATING`, `CANCELLED`.
**The UI shows success only for `CONFIRMED`.**

### `POST /bookings` (W1)

Headers: `Idempotency-Key`, `X-User-Id`.

```json
{
  "event_id": "0d9f7f0e-52a4-4a53-8f0b-0a4a2f5f1c10",
  "seat_ids": ["5b0c6a52-6a0e-4c0e-8f43-6f2a4f0f7b01"]
}
```

`201`:

```json
{
  "booking_id": "c1f7f2f4-9a55-4b0f-9a0e-6d1b8a7e2b33",
  "status": "SEATS_HELD",
  "hold_expires_at": "2027-01-08T18:05:00Z",
  "amount_cents": 15000
}
```

Errors: `404`, `409 seats_unavailable`, `409 not_on_sale`, `422`, `503 inventory_unavailable` (inventory is down or slower than 2 s).

Booking saves a `PENDING` row **before** it calls inventory. If the call times out but the hold was made, a retry with the same key finds that hold instead of reporting the user's own seats as taken.

### `GET /bookings/{booking_id}` (W1)

`200`, or `404` (also for another user's booking).

```json
{
  "booking_id": "c1f7f2f4-9a55-4b0f-9a0e-6d1b8a7e2b33",
  "event_id": "0d9f7f0e-52a4-4a53-8f0b-0a4a2f5f1c10",
  "seat_ids": ["5b0c6a52-6a0e-4c0e-8f43-6f2a4f0f7b01"],
  "amount_cents": 15000,
  "status": "PAYMENT_REQUESTED",
  "hold_expires_at": "2027-01-08T18:05:00Z",
  "created_at": "2027-01-08T18:00:00Z",
  "updated_at": "2027-01-08T18:01:10Z",
  "steps": [
    {"step": "seats_held", "status": "done", "at": "2027-01-08T18:00:00Z"},
    {"step": "payment", "status": "pending", "at": null},
    {"step": "seats_confirmed", "status": "pending", "at": null},
    {"step": "ticket_issued", "status": "pending", "at": null}
  ]
}
```

Step status: `pending`, `done`, `failed`, `compensated`.

### `POST /bookings/{booking_id}/pay` (W2)

Headers: `Idempotency-Key`, `X-User-Id`. Body: `{"card_last4": "4242"}`.
Returns `202 {"booking_id": "...", "status": "PAYMENT_REQUESTED"}`.
Errors: `404`, `409 hold_expired`, `409 invalid_state` (already paid with another key), `409 idempotency_key_reused` (same key, other card), `422`.

`202` only means that the payment has started. Follow the booking until it is `CONFIRMED` or `CANCELLED`.

### `GET /bookings/{booking_id}/stream` (W2)

Server-sent events. Sends the current state on connect, then again on every change.
Event name `booking`; data is the same JSON as `GET /bookings/{booking_id}`, always the complete booking.

Header: `X-User-Id`, so it has to be read with `fetch` (D8). Errors: `404`, `422`, before the stream starts.
The stream ends after `CONFIRMED` or `CANCELLED`. If it ends earlier, connect again. At least every 10 s there is a line, a comment (`: ...`) if nothing changed.
The gateway must not use its 3 s timeout (D6) for this path, and must pass on every event immediately.

## 5. Messages

Envelope, the same for every message:

```json
{
  "message_id": "9b1f0c5e-0c5b-4f0a-8e57-3f2d1c0b9a88",
  "type": "booking.created",
  "occurred_at": "2027-01-08T18:00:00Z",
  "aggregate_id": "c1f7f2f4-9a55-4b0f-9a0e-6d1b8a7e2b33",
  "correlation_id": "7f3a1c1e-3b0e-4b57-9c52-0d3c0f6f1a11",
  "payload": {}
}
```

- `aggregate_id` is always equal to the Kafka key. Trace context goes in the Kafka headers.
- Delivery is at-least-once: consumers skip a `message_id` they have already processed.
- A message that fails 5 times goes to `<topic>.dlq` as `{"topic", "error", "value"}`, where `value` is the original message as text, so the messages behind it are not blocked. The service also lists it at `GET /admin/dlq`, and `POST /admin/dlq/{id}/redrive` sends it again (both internal only, D5).
- Consumers ignore unknown fields and unknown types. Adding a field is safe; renaming or removing one needs a PR approved by the consumers.

| Topic | Type | Key | Payload | Consumer |
|---|---|---|---|---|
| `evt.booking` | `booking.created` (W1) | `booking_id` | `booking_id, event_id, user_id, seat_ids, amount_cents, hold_expires_at` | none yet |
| `cmd.payments` | `payments.authorize` | `booking_id` | `booking_id, amount_cents, card_last4` | payments |
| `cmd.payments` | `payments.refund` | `booking_id` | `booking_id` | payments |
| `evt.payments` | `payment.authorized` | `booking_id` | `booking_id, payment_id` | booking |
| `evt.payments` | `payment.declined` | `booking_id` | `booking_id, reason` | booking |
| `evt.payments` | `payment.refunded` | `booking_id` | `booking_id, payment_id` | booking |
| `cmd.inventory` | `inventory.confirm` | `booking_id` | `booking_id, hold_id` | inventory |
| `cmd.inventory` | `inventory.release` | `booking_id` | `booking_id, hold_id` | inventory |
| `evt.inventory` | `seats.confirmed` | `booking_id` | `booking_id, hold_id` | booking |
| `evt.inventory` | `seats.confirm_failed` | `booking_id` | `booking_id, hold_id, reason` | booking |
| `evt.inventory` | `seats.released` | `booking_id` | `booking_id, hold_id` | booking |
| `evt.inventory` | `hold.expired` | `booking_id` | `booking_id, hold_id` | booking |
| `evt.inventory` | `seat.held` | `seat_id` | `event_id, seat_id, version` | events |
| `evt.inventory` | `seat.released` | `seat_id` | `event_id, seat_id, version, reason` | events |
| `evt.inventory` | `seat.sold` | `seat_id` | `event_id, seat_id, version` | events |
| `cmd.tickets` | `tickets.issue` | `booking_id` | `booking_id, event_id, user_id, seat_ids` | tickets |
| `evt.tickets` | `ticket.issued` | `booking_id` | `booking_id, ticket_ids` | booking |
| `evt.tickets` | `ticket.failed` | `booking_id` | `booking_id, reason` | booking |

`seat.*` (one seat, for the read model) and `seats.*` (one booking, for the saga) are different messages.
`seat.released` reasons: `expired`, `payment_declined`, `ticket_failed`.

**Payments** is a mock provider. A booking is charged at most once: the inbox skips a repeated message, and `booking_id` is unique in the payments table, so a second `payments.authorize` gets the first answer again. `POST /admin/chaos` with `{"delay_ms", "failure_rate"}` makes it slow or unreliable for experiments (internal only, D5).

## 6. Saga (W2)

| State | Input | New state | Commands |
|---|---|---|---|
| `PENDING` | `hold.expired` | `CANCELLED` | – |
| `SEATS_HELD` | `POST /pay` | `PAYMENT_REQUESTED` | `payments.authorize` |
| `SEATS_HELD` | `hold.expired` | `CANCELLED` | – |
| `PAYMENT_REQUESTED` | `payment.authorized` | `PAID` | `inventory.confirm` |
| `PAYMENT_REQUESTED` | `payment.declined` | `COMPENSATING` | `inventory.release` |
| `PAID` | `seats.confirmed` | `SEATS_CONFIRMED` | `tickets.issue` |
| `PAID` | `seats.confirm_failed` | `COMPENSATING` | `payments.refund` |
| `SEATS_CONFIRMED` | `ticket.issued` | `CONFIRMED` | – |
| `SEATS_CONFIRMED` | `ticket.failed` | `COMPENSATING` | `payments.refund` + `inventory.release` |
| `COMPENSATING` | every requested `payment.refunded` / `seats.released` has arrived | `CANCELLED` | – |

Any other combination is logged and ignored. The code is `services/booking/app/domain/saga.py`; its test tries every input in every state.

- **`PENDING` + `hold.expired`:** inventory held the seats, but its answer got lost and the user did not try again.
- **`inventory.confirm`** always gets an answer: `seats.confirm_failed` has the reason `hold_expired`, `invalid_state` or `not_found`.
- **The hold expires while payment is running:** `hold.expired` is ignored in `PAYMENT_REQUESTED` and `PAID`. Booking waits for the payment result, then `inventory.confirm` fails and the user is refunded. A payment can therefore never be forgotten.
- **`inventory.release`** changes only seats that still belong to that `hold_id`, whether `HELD` or `SOLD`. It answers `seats.released` even if there was nothing left to release.
- **Tickets** creates all tickets of a booking or none.