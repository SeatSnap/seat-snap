from fastapi import APIRouter


def health_router(service: str) -> APIRouter:
    """Liveness and readiness endpoints used by Compose healthchecks and k8s probes."""
    router = APIRouter(tags=["health"])

    @router.get("/health/live")
    def live() -> dict[str, str]:
        return {"status": "ok", "service": service}

    @router.get("/health/ready")
    def ready() -> dict[str, str]:
        # Later: check DB / broker connections here.
        return {"status": "ok", "service": service}

    return router
