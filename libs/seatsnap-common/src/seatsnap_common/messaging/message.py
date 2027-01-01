from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from fastapi.encoders import jsonable_encoder

from seatsnap_common.correlation import correlation_id


def build_message(type: str, key: UUID, payload: dict[str, Any]) -> dict[str, Any]:
    """The envelope every SeatSnap message has, see docs/design/contracts.md section 5."""
    message = {
        "message_id": uuid4(),
        "type": type,
        "occurred_at": datetime.now(UTC),
        "aggregate_id": key,
        # Background jobs, like the expiry of holds, do not belong to a request.
        "correlation_id": correlation_id.get() or str(uuid4()),
        "payload": payload,
    }
    encoded: dict[str, Any] = jsonable_encoder(message)
    return encoded
