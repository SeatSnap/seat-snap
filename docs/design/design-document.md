# I. User Stories

- **US1 – Search events by artist, city, and date**
Given a user is on the SeatSnap home page with seeded events in the catalog,
When they filter by artist, city, and/or date,
Then the system returns matching concerts with title, venue, city, and date.

- **US2 – View the live seat map of an event**
Given a user selects an event from the search results,
When they open the event detail page,
Then they see the venue seat map showing current availability (available, held, sold) for every seat.

- **US3 – Hold seats with a 5-min countdown, with no double selling**
Given a user views available seats on the live seat map,
When they select one or more seats and click hold,
Then the seats are atomically reserved for 5 minutes with a visible countdown timer, and no other user can hold or buy the same seats during that window.

- **US4 – Pay and receive a ticket; seats are released if payment fails**
Given a user has an active seat hold,
When they submit a valid payment, they receive a unique ticket; when payment fails or the hold expires, the seats are automatically released back to available status.

- **US5 – See my tickets (logged in)**
Given an authenticated user navigates to "My Tickets",
When the page loads,
Then the user sees a list of their purchased tickets for upcoming and past events.

# II. Out of Scope

The following features are explicitly excluded from SeatSnap to keep the project focused on core distributed-systems challenges (flash-sale concurrency, sagas, consistency, observability, and deployment):

- **Real payments:** Payment processing is simulated via a mock `payments` service; no real payment gateway (e.g., Stripe) or financial transactions are integrated.
- **Refunds after the event:** While failed payments automatically trigger a compensating seat release during checkout, post-purchase cancellations and refunds after an event are not supported.
- **Venue management UI:** Venues, seat-map layouts, and events are populated via seed scripts and backend APIs rather than an admin web interface.
- **Email delivery:** Tickets are viewed directly in the "My Tickets" section of the web app; confirmation emails and PDF email attachments are not sent.

# III. Business Capabilities

- **Catalog:** Manages concert listings, artists, venues, seat-map layouts, and event metadata (dates, `on_sale_at` timestamps, pricing).
- **Search:** Lets users filter and discover concerts quickly by artist, city, and date without putting load on transactional databases.
- **Inventory:** Tracks individual seat availability and enforces atomic 5-minute seat holds to prevent double-selling during flash sales.
- **Booking:** Orchestrates the end-to-end purchase workflow (hold → pay → issue ticket) and handles compensations when a step fails.
- **Payment:** Processes mock payments, tracks payment records, and supports decline/failure simulation.
- **Ticketing:** Generates unique tickets after successful payment and serves users their purchased tickets.
- **Identity:** Handles user authentication and authorization (introduced via Keycloak in Week 4).

# IV. Service Boundaries with Reasoning

- **`gateway` (API Edge & Routing):** Acts as the single entry point for the frontend. It owns no persistent data. Keeping routing, timeouts, `X-Correlation-Id` propagation, and upstream error mapping in one stateless service prevents the frontend from needing to know internal service addresses and simplifies CORS, security headers, and aggregated health checks (`/api/health`). It is called directly by the `frontend` (via NGINX) and calls `events`, `booking`, and `tickets`.
- **`events` (Catalog & Search):** Covers the event catalog and concert discovery bounded contexts. It owns the `events` and `venues` tables (including JSON seat-map layouts), the search index in OpenSearch (Week 2), and cached read models in Valkey. It is separated from transactional services because browse and search traffic is heavily read-skewed and benefits from caching and full-text search without competing for database locks with flash-sale seat holds. It is called by `gateway` and consumes seat-status update messages from `inventory` (via Redpanda) to keep its seat-map read model updated.
- **`inventory` (Seat Inventory & Holds):** Covers the seat-allocation bounded context. It owns the `seats` and `holds` tables, including seat statuses (`AVAILABLE`, `HELD`, `SOLD`), hold expirations, and `on_sale_at` enforcement. It is isolated so that strong consistency and atomic row-level updates can be maintained under high flash-sale contention without interference from browsing, payment processing, or ticket generation. It is called synchronously by `booking` (for holds) and `events` (for initial seat-map reads), and it publishes seat-status updates asynchronously to Redpanda.
- **`booking` (Booking Orchestration / Saga):** Covers the order-lifecycle bounded context. It owns the `bookings table`, saga state transitions (`PENDING` → `SEATS_HELD` → `PAYMENT_REQUESTED` → `PAID` → `TICKET_ISSUED` → `CONFIRMED`, plus `COMPENSATING` →` CANCELLED`/`FAILED`), and `idempotency_keys`. It is separated so the multi-step distributed workflow and its compensation logic live in one place rather than being scattered across inventory, payments, and tickets. It is called synchronously by gateway, calls `inventory` synchronously to hold/release seats, and exchanges asynchronous commands and replies with `payments` and `tickets` via Redpanda.
- **`payments` (Mock Payment Processing):** Covers the payment bounded context. It owns the `payments` database table recording transaction attempts, statuses, and amounts. Isolating payments keeps payment logic, idempotency, and failure simulation (such as declined cards or injected latency during chaos testing) decoupled from booking state and inventory locks. It is triggered asynchronously by `booking` commands via Redpanda and replies with `PaymentSucceeded` or `PaymentFailed` events.
- **`tickets` (Ticket Issuance):** Covers the fulfillment bounded context. It owns the `tickets` table with uniqueness constraints ensuring one ticket per purchased seat. Separating ticket issuance keeps post-payment fulfillment resilient—if ticket creation is briefly slow or retried, the payment is already safely recorded and the saga can retry issuance without blocking checkout. It consumes ticket-issuance commands from `booking` via Redpanda, replies with `TicketIssued`, and serves user ticket lookups ("My Tickets") via `gateway`.

## V. Architecture Diagrams (Mermaid)

### Context Diagram

```mermaid
flowchart TB
    User(["Concertgoer<br/>(Web Browser)"])
    Teacher(["Reviewer / Teacher<br/>(Demo & Monitoring)"])

    SeatSnap["<b>SeatSnap System</b><br/>Concert ticket booking platform<br/>with flash-sale seat holds"]

    User -->|"Searches events, views seat maps,<br/>holds seats, pays, views tickets (HTTPS)"| SeatSnap
    Teacher -->|"Inspects live site, health checks,<br/>and Grafana dashboards (HTTPS)"| SeatSnap
```

### Container Diagram

```mermaid
flowchart TB
    User(["User Browser"])

    subgraph Edge["Edge / Reverse Proxy"]
        Caddy["Caddy<br/>(HTTPS / Reverse Proxy)"]
        FE["Frontend<br/>(React SPA + NGINX)"]
    end

    subgraph Core["Application Services (FastAPI)"]
        GW["gateway"]
        EV["events"]
        INV["inventory"]
        BK["booking"]
        PAY["payments"]
        TKT["tickets"]
    end

    subgraph Data["Data Stores & Messaging"]
        DB_EV[("Postgres<br/>DB: events")]
        DB_INV[("Postgres<br/>DB: inventory")]
        DB_BK[("Postgres<br/>DB: booking")]
        DB_PAY[("Postgres<br/>DB: payments")]
        DB_TKT[("Postgres<br/>DB: tickets")]
        RP[("Redpanda<br/>(Kafka-compatible)")]
        VK[("Valkey<br/>(Cache)")]
        OS[("OpenSearch<br/>(Search Index)")]
        KC["Keycloak<br/>(Auth - Week 4)"]
    end

    User -->|HTTPS| Caddy
    Caddy --> FE
    Caddy -.->|auth.seatsnap.*| KC
    FE -->|"REST /api/* (+ SSE)"| GW

    GW -->|REST| EV
    GW -->|REST| BK
    GW -->|REST| TKT
    GW -.->|JWT Validation| KC

    EV -->|REST sync| INV
    BK -->|"REST sync (hold / release)"| INV

    EV --> DB_EV
    EV --> VK
    EV --> OS
    INV --> DB_INV
    BK --> DB_BK
    PAY --> DB_PAY
    TKT --> DB_TKT

    BK <-->|"Async commands/events"| RP
    PAY <-->|"Async commands/events"| RP
    TKT <-->|"Async commands/events"| RP
    INV -->|"Seat updates"| RP
    RP -->|"Seat updates"| EV
```

---

## VI. Booking Flow Sequence Diagram

```mermaid
sequenceDiagram
    actor U as User
    participant FE as Frontend
    participant GW as gateway
    participant BK as booking
    participant INV as inventory
    participant RP as Redpanda
    participant PAY as payments
    participant TKT as tickets

    U->>FE: Select seats & click "Hold seats"
    FE->>GW: POST /api/bookings (Idempotency-Key)
    GW->>BK: Forward request
    BK->>INV: POST /holds (sync REST, 2s timeout)

    alt Seats available
        INV-->>BK: 201 Created {hold_id, expires_at}
        BK-->>GW: 201 {booking_id, SEATS_HELD, expires_at}
        GW-->>FE: Return hold + 5-min countdown
    else Already taken / conflict
        INV-->>BK: 409 Conflict {unavailable_seat_ids}
        BK-->>GW: 409 Conflict
        GW-->>FE: "Sorry, someone was faster"
    end

    U->>FE: Submit payment
    FE->>GW: POST /api/bookings/{id}/pay
    GW->>BK: Start payment saga
    BK->>RP: Publish RequestPayment (async)
    RP->>PAY: Consume RequestPayment

    alt Payment succeeds
        PAY->>RP: Publish PaymentSucceeded
        RP->>BK: Update state -> PAID
        BK->>RP: Publish IssueTicket (async)
        RP->>TKT: Consume IssueTicket
        TKT->>RP: Publish TicketIssued
        RP->>BK: Update state -> CONFIRMED
        BK-->>U: Ticket issued (available in My Tickets)
    else Payment fails (compensation branch)
        PAY->>RP: Publish PaymentFailed
        RP->>BK: Update state -> COMPENSATING
        BK->>INV: POST /holds/{id}/release (compensation)
        INV-->>BK: Seats returned to AVAILABLE
        BK->>RP: Update state -> CANCELLED / FAILED
        BK-->>U: Payment declined, seats released
    end
```

---

## VII. Communication: Sync vs. Async

| Interaction | Style | Why |
| --- | --- | --- |
| `frontend → gateway` | **Sync (REST)** | The user interface needs an immediate response to render pages, errors, and correlation IDs. |
| `gateway → events` / `booking` / `tickets` | **Sync (REST)** | Direct request/response routing with explicit timeouts (2 s) so downstream failures surface cleanly as `503`/`504`. |
| `booking → inventory` (hold) | **Sync (REST)** | Seat holds require strong consistency and an immediate `201` or `409` answer before starting checkout or the 5-minute countdown. |
| `events → inventory` (seat map, W1) | **Sync (REST)** | Provides live seat statuses directly in Week 1 before the async read model and cache are added in Week 2. |
| `booking ↔ payments` | **Async (Redpanda)** | Decouples checkout from payment latency and allows reliable retries/idempotency via the saga and inbox/outbox patterns. |
| `booking ↔ tickets` | **Async (Redpanda)** | Fulfillment happens after payment succeeds; async delivery ensures brief ticket-service hiccups don't fail the payment. |
| `inventory → events` (seat updates) | **Async (Redpanda)** | Keeps the read model and search index eventually consistent without coupling read traffic to the transactional hold path. |
| `booking → inventory` (release) | **Sync (REST) / Compensating** | Releases held seats explicitly on payment failure so seats return to `AVAILABLE` promptly. |