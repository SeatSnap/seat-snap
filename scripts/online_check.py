"""Online health check of one environment (used by .github/workflows/online-check.yml).

1. GET /api/health
2. Synthetic booking (only with SYNTHETIC_BOOKING=true): hold the health check seat, pay with a
   mock card, wait for CONFIRMED, then cancel so the seat is free for the next run.

Settings come from environment variables: BASE_URL, and for the booking HEALTH_EVENT_ID and
HEALTH_SEAT_ID (the seed's "Health Check Event", seat Z-99). Standard library only.
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid
from typing import Any

TEST_USER_ID = "00000000-0000-4000-8000-00000000c4ec"  # the synthetic user
CARD_LAST4 = "4242"  # any card except 0002 (declined) is authorized
POLL_SECONDS = 2
SAGA_TIMEOUT_SECONDS = 60


class CheckFailed(Exception):
    pass


def request(
    method: str, url: str, expected: int | tuple[int, ...], body: Any = None, **headers: str
) -> Any:
    """Send one request and return the JSON answer. Header X_User_Id is sent as X-User-Id."""
    sent = {name.replace("_", "-"): value for name, value in headers.items()}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        sent["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=sent, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            status, raw = response.status, response.read()
    except urllib.error.HTTPError as error:
        status, raw = error.code, error.read()
    except OSError as error:  # DNS, refused, TLS, timeout
        raise CheckFailed(f"{method} {url}: {error}") from error

    text = raw.decode(errors="replace")
    if status not in (expected if isinstance(expected, tuple) else (expected,)):
        raise CheckFailed(f"{method} {url}: HTTP {status} {text[:300]}")
    try:
        return json.loads(text) if text else None
    except ValueError as error:
        raise CheckFailed(f"{method} {url}: answer is not JSON: {text[:100]}") from error


def check_health(base: str, attempts: int = 3) -> None:
    """A few attempts, so a redeploy in progress does not raise an alert."""
    for attempt in range(1, attempts + 1):
        try:
            request("GET", f"{base}/api/health", 200)
            return
        except CheckFailed:
            if attempt == attempts:
                raise
            time.sleep(10)


def wait_for(url: str, wanted: str, failed: tuple[str, ...] = ()) -> None:
    deadline = time.monotonic() + SAGA_TIMEOUT_SECONDS
    while True:
        status = request("GET", url, 200, X_User_Id=TEST_USER_ID)["status"]
        if status == wanted:
            return
        if status in failed or time.monotonic() > deadline:
            raise CheckFailed(f"booking is {status}, expected {wanted}")
        time.sleep(POLL_SECONDS)


def cancel(booking_url: str) -> None:
    request("POST", f"{booking_url}/cancel", (200, 202), X_User_Id=TEST_USER_ID,
            Idempotency_Key=str(uuid.uuid4()))
    wait_for(booking_url, "CANCELLED")


def synthetic_booking(base: str, event_id: str, seat_id: str) -> None:
    created = request(
        "POST",
        f"{base}/api/bookings",
        201,
        {"event_id": event_id, "seat_ids": [seat_id]},
        X_User_Id=TEST_USER_ID,
        Idempotency_Key=str(uuid.uuid4()),
    )
    url = f"{base}/api/bookings/{created['booking_id']}"
    try:
        request("POST", f"{url}/pay", 202, {"card_last4": CARD_LAST4},
                X_User_Id=TEST_USER_ID, Idempotency_Key=str(uuid.uuid4()))
        wait_for(url, "CONFIRMED", failed=("COMPENSATING", "CANCELLED"))
    except CheckFailed:
        try:
            cancel(url)  # best effort: do not leave the seat taken
        except CheckFailed as error:
            print(f"cleanup also failed: {error}")
        raise
    print("booking CONFIRMED")
    cancel(url)
    print("booking cancelled, seat is free again")


def main() -> int:
    base = os.environ.get("BASE_URL", "").rstrip("/")
    try:
        if not base:
            raise CheckFailed("BASE_URL is empty: set the STAGING_URL / PROD_URL variable")
        check_health(base)
        print("health OK")

        if os.environ.get("SYNTHETIC_BOOKING") != "true":
            print("::warning::Synthetic booking is switched off: only /api/health was checked")
            return 0
        event_id = os.environ.get("HEALTH_EVENT_ID", "")
        seat_id = os.environ.get("HEALTH_SEAT_ID", "")
        if not event_id or not seat_id:
            raise CheckFailed("set the HEALTH_EVENT_ID and HEALTH_SEAT_ID variables")
        synthetic_booking(base, event_id, seat_id)
    except CheckFailed as error:
        print(f"::error::{error}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
