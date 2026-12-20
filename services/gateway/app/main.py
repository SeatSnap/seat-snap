from fastapi import FastAPI
from seatsnap_common.health import health_router

SERVICE = "gateway"

app = FastAPI(title=f"SeatSnap {SERVICE}")
app.include_router(health_router(SERVICE))


@app.get("/")
def hello() -> dict[str, str]:
    return {"service": SERVICE, "message": "hello"}


@app.get("/events")
def list_events() -> list[dict[str, str]]:
    """Stub so CI smoke can call GET /api/events. Replaced by the real proxy to the events service."""
    return []
