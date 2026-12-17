"""RFC 9457 problem details with stable codes (ADR-020)."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.i18n import negotiate_locale, translate

logger = logging.getLogger("app.errors")
PROBLEM_JSON = "application/problem+json"
STATUS_CODES = {
    400: "bad_request",
    401: "unauthenticated",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    422: "validation_failed",
}


class ApiError(Exception):
    """Raise from services and routes; rendered as problem details."""

    def __init__(
        self,
        status: int,
        code: str,
        detail: str | None = None,
        errors: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.detail = detail
        self.errors = errors or []


def not_found() -> ApiError:
    return ApiError(404, "not_found")


def forbidden() -> ApiError:
    return ApiError(403, "forbidden")


def conflict(code: str, detail: str | None = None) -> ApiError:
    return ApiError(409, code, detail)


def problem(request: Request, status: int, code: str, detail: str | None, errors=None):
    locale = negotiate_locale(request.headers.get("accept-language"))
    body: dict[str, Any] = {
        "type": f"https://university.example.edu/problems/{code.replace('_', '-')}",
        "title": translate(code, locale),
        "status": status,
        "code": code,
        "detail": detail or translate(code, locale),
        "instance": request.url.path,
    }
    if errors:
        body["errors"] = errors
    request_id = getattr(request.state, "request_id", None)
    if request_id:
        body["request_id"] = request_id
    return JSONResponse(body, status_code=status, media_type=PROBLEM_JSON)


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(request: Request, exc: ApiError):
        return problem(request, exc.status, exc.code, exc.detail, exc.errors)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError):
        errors = [
            {
                "field": ".".join(str(part) for part in error["loc"] if part != "body"),
                "code": error["type"],
                "message": error["msg"],
            }
            for error in exc.errors()
        ]
        return problem(request, 422, "validation_failed", None, errors)

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException):
        code = STATUS_CODES.get(exc.status_code, "bad_request")
        return problem(request, exc.status_code, code, None)

    @app.exception_handler(Exception)
    async def _unexpected(request: Request, exc: Exception):
        logger.exception("unhandled error", extra={"path": request.url.path})
        return problem(request, 500, "internal_error", None)
