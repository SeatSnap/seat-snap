"""Errors in the shape agreed in docs/design/contracts.md, section 2."""

from collections.abc import Mapping
from http import HTTPStatus
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException


class ErrorResponse(BaseModel):
    error: str
    message: str
    correlation_id: str
    details: dict[str, Any] | None = None


class ApiError(Exception):
    def __init__(
        self, status: int, error: str, message: str, details: dict[str, Any] | None = None
    ) -> None:
        super().__init__(message)
        self.status = status
        self.error = error
        self.message = message
        self.details = details


def _to_response(
    request: Request, exc: ApiError, headers: Mapping[str, str] | None = None
) -> JSONResponse:
    body = ErrorResponse(
        error=exc.error,
        message=exc.message,
        correlation_id=request.headers.get("X-Correlation-Id") or str(uuid4()),
        details=exc.details,
    )
    return JSONResponse(body.model_dump(), status_code=exc.status, headers=headers)


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def on_api_error(request: Request, exc: ApiError) -> JSONResponse:
        return _to_response(request, exc)

    @app.exception_handler(RequestValidationError)
    async def on_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        fields = [{"field": e["loc"], "problem": e["msg"]} for e in exc.errors()]
        error = ApiError(
            422,
            "validation_error",
            "The request is not valid.",
            jsonable_encoder({"fields": fields}),
        )
        return _to_response(request, error)

    @app.exception_handler(HTTPException)
    async def on_http_error(request: Request, exc: HTTPException) -> JSONResponse:
        """Errors raised by FastAPI itself: unreadable body, unknown path, wrong method."""
        if exc.status_code == 400:
            return _to_response(
                request, ApiError(422, "validation_error", "The request body is not readable.")
            )
        code = HTTPStatus(exc.status_code).name.lower()
        return _to_response(request, ApiError(exc.status_code, code, str(exc.detail)), exc.headers)
