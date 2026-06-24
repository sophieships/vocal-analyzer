"""FastAPI application factory for the vocal-analyzer web frontend."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles

from vocal_analyzer import __version__
from vocal_analyzer.web.api import reconcile_abandoned_jobs, router
from vocal_analyzer.web.benchmark_api import benchmark_router
from vocal_analyzer.web.docs_router import docs_router
from vocal_analyzer.web.errors import (
    CODE_VALIDATION_FAILED,
    ApiError,
    api_error_response,
    format_pydantic_message,
    scrub_pydantic_errors,
)
from vocal_analyzer.web.realtime_api import realtime_router

STATIC_DIR = Path(__file__).parent / "static"


class RevalidatingStaticFiles(StaticFiles):
    """StaticFiles that forbids heuristic freshness caching.

    Without ``Cache-Control``, browsers apply heuristic freshness to the
    shell's JS/CSS and keep serving stale bundles across plain reloads —
    fixes looked unshipped until a manual hard refresh. ``no-cache`` forces
    revalidation on every use; the ETag/Last-Modified pair StaticFiles
    already sends turns those checks into cheap 304s, so a local-first app
    pays nothing for always being current.
    """

    def file_response(self, *args: object, **kwargs: object) -> object:
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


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
    handle. ``message`` joins all errors the same way the in-route
    helper does; ``details["errors"]`` carries the full scrubbed list.
    """
    del request  # unused
    errors = exc.errors()
    return api_error_response(
        ApiError(
            code=CODE_VALIDATION_FAILED,
            # ``format_pydantic_message`` is shared with web.api so the
            # text is identical regardless of which 422 path fires.
            message=format_pydantic_message(errors) or "validation failed",
            status=422,
            # ``scrub_pydantic_errors`` strips ``ctx.error`` instances
            # (raw ``ValueError`` objects from custom validators) which
            # would otherwise crash JSONResponse.
            details={"errors": scrub_pydantic_errors(errors)},
        ),
    )


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    app = FastAPI(title="Vocal Analyzer", version=__version__)
    app.add_exception_handler(
        RequestValidationError,
        _validation_exception_handler,
    )
    app.include_router(router, prefix="/api/v1")
    app.include_router(benchmark_router, prefix="/api/v1/benchmarks")
    app.include_router(realtime_router, prefix="/api/v1")

    app.router.on_startup.append(reconcile_abandoned_jobs)
    # The docs router must land before the root StaticFiles mount below.
    # StaticFiles is mounted at ``/`` with ``html=True``, which would
    # otherwise swallow ``/docs`` requests and return a 404 from the
    # static filesystem instead of reaching the pre-rendered docs HTML.
    app.include_router(docs_router)
    app.mount(
        "/",
        RevalidatingStaticFiles(directory=str(STATIC_DIR), html=True),
        name="static",
    )
    return app
