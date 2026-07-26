"""FastAPI application factory for the vocal-analyzer web frontend."""

from __future__ import annotations

import asyncio
import logging
import os
import threading
from contextlib import suppress
from os import PathLike
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from starlette.responses import Response
from starlette.types import Scope

from vocal_analyzer import __version__
from vocal_analyzer.web.analysis_runtime import (
    prune_errored_jobs,
    reconcile_abandoned_jobs,
)
from vocal_analyzer.web.api import router
from vocal_analyzer.web.benchmark_api import benchmark_router
from vocal_analyzer.web.docs_router import docs_router
from vocal_analyzer.web.errors import (
    CODE_VALIDATION_FAILED,
    ApiError,
    RaisedApiError,
    api_error_response,
    format_pydantic_message,
    scrub_pydantic_errors,
)
from vocal_analyzer.web.jobs_api import jobs_router
from vocal_analyzer.web.realtime_api import realtime_router
from vocal_analyzer.web.references_api import references_router
from vocal_analyzer.web.security import (
    add_shared_secret_middleware,
    load_shared_secret,
    log_guard_posture,
)
from vocal_analyzer.web.sessions_api import sessions_router

STATIC_DIR = Path(__file__).parent / "static"
logger = logging.getLogger(__name__)
ERRORED_JOB_SWEEP_INTERVAL_SECONDS = 24 * 60 * 60
_ERRORED_JOB_SWEEP_TASK_STATE = "errored_job_sweep_task"
_ERRORED_JOB_SWEEP_STOP_STATE = "errored_job_sweep_stop"
_ERRORED_JOB_SWEEP_WORKER_STOP_STATE = "errored_job_sweep_worker_stop"


async def _run_periodic_errored_job_prune(
    stop: asyncio.Event,
    worker_stop: threading.Event,
    interval_seconds: float = ERRORED_JOB_SWEEP_INTERVAL_SECONDS,
) -> None:
    """Re-run retention off-loop, single-flight, until shutdown asks it to stop."""
    while not stop.is_set():
        with suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), timeout=interval_seconds)
        if stop.is_set():
            return
        try:
            await asyncio.to_thread(prune_errored_jobs, should_stop=worker_stop.is_set)
        except Exception:
            # A periodic maintenance failure must not silently disable all
            # future retention runs for the lifetime of the server. Individual
            # row/storage failures are already isolated by the sweep; this is
            # the last-resort task boundary for an unexpected defect.
            logger.exception(
                "Periodic errored-job retention sweep failed; the next "
                "scheduled run will retry."
            )


def _start_periodic_errored_job_prune(
    app: FastAPI,
    *,
    interval_seconds: float = ERRORED_JOB_SWEEP_INTERVAL_SECONDS,
) -> None:
    """Start one per-app scheduler; each run reads the current retention config."""
    existing = getattr(app.state, _ERRORED_JOB_SWEEP_TASK_STATE, None)
    if existing is not None and not existing.done():
        return
    stop = asyncio.Event()
    worker_stop = threading.Event()
    task = asyncio.create_task(
        _run_periodic_errored_job_prune(stop, worker_stop, interval_seconds)
    )
    setattr(app.state, _ERRORED_JOB_SWEEP_STOP_STATE, stop)
    setattr(app.state, _ERRORED_JOB_SWEEP_WORKER_STOP_STATE, worker_stop)
    setattr(app.state, _ERRORED_JOB_SWEEP_TASK_STATE, task)


async def _stop_periodic_errored_job_prune(app: FastAPI) -> None:
    """Cooperatively stop and join the scheduler and any active worker sweep."""
    task = getattr(app.state, _ERRORED_JOB_SWEEP_TASK_STATE, None)
    if task is None:
        return
    stop = getattr(app.state, _ERRORED_JOB_SWEEP_STOP_STATE, None)
    if stop is not None:
        stop.set()
    worker_stop = getattr(app.state, _ERRORED_JOB_SWEEP_WORKER_STOP_STATE, None)
    if worker_stop is not None:
        worker_stop.set()
    try:
        # The supervisor (uvicorn's shutdown grace timeout) may cancel this
        # handler; the state must still be cleared so a restart can schedule a
        # fresh task instead of finding a stale cancelled one.
        with suppress(asyncio.CancelledError):
            await task
    finally:
        setattr(app.state, _ERRORED_JOB_SWEEP_TASK_STATE, None)
        setattr(app.state, _ERRORED_JOB_SWEEP_STOP_STATE, None)
        setattr(app.state, _ERRORED_JOB_SWEEP_WORKER_STOP_STATE, None)


class RevalidatingStaticFiles(StaticFiles):
    """StaticFiles that forbids heuristic freshness caching.

    Without ``Cache-Control``, browsers apply heuristic freshness to the
    shell's JS/CSS and keep serving stale bundles across plain reloads —
    fixes looked unshipped until a manual hard refresh. ``no-cache`` forces
    revalidation on every use; the ETag/Last-Modified pair StaticFiles
    already sends turns those checks into cheap 304s, so a local-first app
    pays nothing for always being current.
    """

    def file_response(
        self,
        full_path: str | PathLike[str],
        stat_result: os.stat_result,
        scope: Scope,
        status_code: int = 200,
    ) -> Response:
        response = super().file_response(full_path, stat_result, scope, status_code)
        response.headers["Cache-Control"] = "no-cache"
        return response


async def _validation_exception_handler(
    request: Request,
    exc: RequestValidationError,
) -> Response:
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


async def _api_exception_handler(request: Request, exc: RaisedApiError) -> Response:
    """Render a raised ``RaisedApiError`` with the structured error envelope.

    This is what lets guards shared between routes (job loading, form
    parsing) raise a structured error instead of returning a
    ``JSONResponse`` that every intermediate caller must pass through.
    """
    del request  # unused
    return api_error_response(exc.error)


def create_app(shared_secret: str | None = None) -> FastAPI:
    """Create and configure the FastAPI application.

    ``shared_secret`` opts into remote-exposure hardening (see
    ``web.security``); when omitted it is read from ``VOCAL_WEB_SECRET``.
    Unset (the localhost default) leaves every route open and adds no
    request-path work. The resolved secret is stashed on ``app.state`` so the
    realtime WebSocket can gate its origin check on the same switch. The
    explicit parameter keeps tests from having to mutate process env.
    """
    app = FastAPI(title="Vocal Analyzer", version=__version__)
    secret = shared_secret if shared_secret is not None else load_shared_secret()
    app.state.shared_secret = secret
    # Posture is logged unconditionally: a typo'd VOCAL_WEB_SECRET silently
    # disabling the guard must be visible in the serve log, not inferred.
    log_guard_posture(secret)
    if secret is not None:
        add_shared_secret_middleware(app, secret)
    app.add_exception_handler(
        RequestValidationError,
        # Starlette types the handler's exc param as the base ``Exception``;
        # ours narrows to ``RequestValidationError`` (the registered type), which
        # is correct at runtime but not assignable to the stub's signature.
        _validation_exception_handler,  # type: ignore[arg-type]
    )
    app.add_exception_handler(
        RaisedApiError,
        # Same narrowing rationale as above.
        _api_exception_handler,  # type: ignore[arg-type]
    )
    app.include_router(router, prefix="/api/v1")
    app.include_router(jobs_router, prefix="/api/v1")
    app.include_router(sessions_router, prefix="/api/v1")
    app.include_router(references_router, prefix="/api/v1")
    app.include_router(benchmark_router, prefix="/api/v1/benchmarks")
    app.include_router(realtime_router, prefix="/api/v1")

    async def run_boot_sweeps() -> None:
        # Off the event loop like the periodic path: both sweeps do storage
        # scans and rmtrees, and a sync on_startup handler runs inline on the
        # loop. Reconcile runs first so any jobs it just flipped to ``error``
        # are freshly stamped and safe from the retention pass (#342); only
        # genuinely old errors go.
        await asyncio.to_thread(reconcile_abandoned_jobs)
        await asyncio.to_thread(prune_errored_jobs)

    app.router.on_startup.append(run_boot_sweeps)
    # Long-lived PWA/tailnet deployments may not restart for weeks. Keep the
    # boot sweep above, then schedule the same idempotent sweep once per day.
    # One task serializes runs; shutdown joins it.
    app.router.on_startup.append(lambda: _start_periodic_errored_job_prune(app))

    async def stop_periodic_errored_job_prune() -> None:
        await _stop_periodic_errored_job_prune(app)

    app.router.on_shutdown.append(stop_periodic_errored_job_prune)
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
