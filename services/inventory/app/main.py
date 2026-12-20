from fastapi import FastAPI
from seatsnap_common.health import health_router

SERVICE = "inventory"

app = FastAPI(title=f"SeatSnap {SERVICE}")
app.include_router(health_router(SERVICE))


@app.get("/")
def hello() -> dict[str, str]:
    return {"service": SERVICE, "message": "hello"}
