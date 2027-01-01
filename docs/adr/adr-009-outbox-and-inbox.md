# ADR-009: Transactional Outbox + Inbox

* **Status:** Proposed
* **Date:** 2027-01-01
* **Co-authors:** @TeoDoraA11 (PM), @mihneabrb (BE1)

## Context

Services save a change in Postgres and tell the others through Redpanda. These are two systems, so one can succeed while the other fails. If a service stops between the two, a payment can be saved without anyone hearing about it. Messages can also arrive twice, for example when a consumer stops before it reports a message as done. Charging a card twice is not acceptable.

## Options Considered

1. **Publish directly after the commit:** Simple, and what we did in week 1.
   * The message is lost if the service stops, or Redpanda is down, at that moment.
2. **Change data capture (Debezium):** Reads the changes from the Postgres log and publishes them.
   * Reliable, but one more system to run on our small server, and the messages follow the table structure.
3. **Kafka transactions ("exactly once"):** Only covers Kafka to Kafka, not our databases.
4. **Outbox + inbox tables:** The message is saved with the change, and sent afterwards. The receiver remembers which messages it has handled.

## Decision

We will use **at-least-once delivery with idempotent consumers**, in `libs/seatsnap-common`:

* **Outbox:** the message is saved in the same transaction as the change. A background task sends it and retries until Redpanda has stored it.
* **Inbox:** the consumer saves the `message_id` in the same transaction as its own changes. A message it already knows is skipped.
* **Dead letters:** after 5 failed attempts a message moves to `<topic>.dlq` and to a table. It can be listed and sent again through `/admin/dlq`.
* **Second protection for payments:** `booking_id` is unique in the payments table, so even two different messages for one booking charge the card once.

## Consequences

* **Positive (+):**
  * No message is lost when a service or Redpanda stops. We tested both: bookings continue while Redpanda is down, and their messages are sent once it is back.
  * A duplicate message has no effect.
  * One broken message does not block the ones behind it.
* **Negative (−):**
  * A message is sent up to about 0.2 s later, because the relay checks the table every 200 ms.
  * Every service that sends and receives messages needs three extra tables. The outbox and inbox grow, so old rows will have to be deleted at some point.
  * With several replicas, messages can be sent out of order. Consumers must handle this: seat messages carry a `version`, and the saga ignores answers it does not expect.
