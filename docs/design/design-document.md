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