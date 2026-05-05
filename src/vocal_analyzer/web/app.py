"""FastAPI application factory for the vocal-analyzer web frontend."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles

from vocal_analyzer.web.api import router
from vocal_analyzer.web.benchmark_api import benchmark_router
from vocal_analyzer.web.docs_router import docs_router
from vocal_analyzer.web.errors import (
    CODE_VALIDATION_FAILED,
    ApiError,
    api_error_response,
)

STATIC_DIR = Path(__file__).parent / "static"


async def _validation_exception_handler(
    request: Request,
    exc: RequestValidationError,
) -> object:
    """Render FastAPI-driven 422s with the structured error envelope.

    Without this override, validation failures from things like
    ``Query(ge=1, le=500)`` come back in FastAPI's default
    ``{"detail": [...]}`` shape, while every hand-written 422 in
    ``web.api`` / ``web.benchmark_api`` uses the structured envelope.
    The override unifies both paths so clients have one shape to
    handle.
    """
    del request  # unused
    errors = exc.errors()
    primary = errors[0] if errors else {}
    loc_parts = [str(p) for p in primary.get("loc", ()) if p != "body"]
    field = ".".join(loc_parts) or "request"
    msg = primary.get("msg", "validation failed")
    return api_error_response(
        ApiError(
            code=CODE_VALIDATION_FAILED,
            message=f"{field}: {msg}" if loc_parts else msg,
            status=422,
            details={"errors": errors},
        ),
    )


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    app = FastAPI(title="Vocal Analyzer", version="0.1.0")
    app.add_exception_handler(
        RequestValidationError, _validation_exception_handler,
    )
    app.include_router(router, prefix="/api")
    app.include_router(benchmark_router, prefix="/api/benchmarks")
    # The docs router must land before the root StaticFiles mount below.
    # StaticFiles is mounted at ``/`` with ``html=True``, which would
    # otherwise swallow ``/docs`` requests and return a 404 from the
    # static filesystem instead of reaching the pre-rendered docs HTML.
    app.include_router(docs_router)
    app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
    return app
