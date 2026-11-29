"""Privacy-filtered browser error reports for the installed HTTP app."""

from __future__ import annotations

import logging
import re
from collections import deque
from collections.abc import Iterable
from time import monotonic

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import Field, ValidationError
from starlette.requests import ClientDisconnect
from starlette.routing import compile_path

from vocal_analyzer.web.dto._base import BaseDTO
from vocal_analyzer.web.errors import (
    API_ERROR_CODES,
    CODE_VALIDATION_FAILED,
    TOO_LARGE_RESPONSES,
    WRITE_GUARD_RESPONSES,
    ApiError,
    ApiErrorEnvelope,
    RaisedApiError,
)

logger = logging.getLogger(__name__)

_MAX_REPORT_BYTES = 8 * 1024
_REPORTS_PER_MINUTE = 10
_WINDOW_SECONDS = 60
_LOGGED_CODES = API_ERROR_CODES | {"error", "unhandledrejection", "NETWORK_ERROR", "HTTP_ERROR"}
_SCREEN_ROUTE = re.compile(
    r"((?:/?#|/)?(?:practice|recordings|progress|settings|benchmarks))(?:/.*)?"
)


class BrowserErrorReport(BaseDTO):
    """One browser error, with only recognized codes and routes retained in logs."""

    code: str = Field(min_length=1, max_length=64)
    message: str = Field(max_length=500)
    route: str = Field(min_length=1, max_length=512)
    status: int | None = Field(default=None, strict=True, ge=100, le=599)


async def _read_report(request: Request) -> BrowserErrorReport:
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > _MAX_REPORT_BYTES:
            raise HTTPException(413, "A browser error report is at most 8 KiB.")
        body.extend(chunk)
    try:
        return BrowserErrorReport.model_validate_json(body)
    except ValidationError as exc:
        raise RaisedApiError(
            ApiError(CODE_VALIDATION_FAILED, "Invalid browser error report.", 422)
        ) from exc


def _log_route(route: str, api_paths: Iterable[str]) -> str:
    path, separator, fragment = route.partition("#")
    path = path.partition("?")[0]
    screen_path = path + separator + fragment.partition("?")[0]
    screen = _SCREEN_ROUTE.fullmatch(screen_path)
    if screen is not None:
        return screen[1]
    if screen_path == "/":
        return screen_path
    if path.startswith("/api/v1/"):
        if path in api_paths:
            return path
        for template in api_paths:
            if "{" in template and compile_path(template)[0].fullmatch(path):
                return template
    return "unknown"


def create_browser_errors_router() -> APIRouter:
    router = APIRouter()
    reports: deque[float] = deque()

    async def log_browser_error(request: Request) -> Response:
        """Record a browser error without retaining message text or route parameters."""
        now = monotonic()
        while reports and reports[0] <= now - _WINDOW_SECONDS:
            reports.popleft()
        if len(reports) >= _REPORTS_PER_MINUTE:
            raise HTTPException(429, "Too many browser error reports.")
        reports.append(now)

        try:
            report = await _read_report(request)
        except ClientDisconnect:
            return Response(status_code=204)
        code = report.code if report.code in _LOGGED_CODES else "unknown"
        route = _log_route(report.route, request.app.openapi()["paths"])
        logger.warning("Browser error code=%s route=%s status=%s", code, route, report.status)
        return Response(status_code=204)

    router.add_api_route(
        "/browser-errors",
        log_browser_error,
        methods=["POST"],
        status_code=204,
        responses={
            **WRITE_GUARD_RESPONSES,
            **TOO_LARGE_RESPONSES,
            422: {"model": ApiErrorEnvelope},
            429: {"model": ApiErrorEnvelope},
        },
        openapi_extra={
            "requestBody": {
                "required": True,
                "content": {"application/json": {"schema": BrowserErrorReport.model_json_schema()}},
            },
        },
    )
    return router
