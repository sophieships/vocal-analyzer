"""FastAPI application factory for the vocal-analyzer web frontend."""

from __future__ import annotations

import asyncio
import logging
import os
import re
import sqlite3
import threading
from collections.abc import Iterable
from concurrent.futures import Executor
from contextlib import suppress
from os import PathLike
from pathlib import PurePath
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import RequestResponseEndpoint
from starlette.responses import PlainTextResponse, Response
from starlette.types import Scope

from vocal_analyzer import __version__
from vocal_analyzer.goal_settlement import settle_unchosen_goal_profile
from vocal_analyzer.storage.atomic import try_lock_root
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.web import analysis_runtime, uploads
from vocal_analyzer.web.analysis_workers import AnalysisResources
from vocal_analyzer.web.api import router
from vocal_analyzer.web.backup_api import backup_router
from vocal_analyzer.web.benchmark_api import benchmark_router
from vocal_analyzer.web.browser_errors_api import create_browser_errors_router
from vocal_analyzer.web.docs_router import docs_router
from vocal_analyzer.web.errors import (
    CODE_HTTP_ERROR,
    CODE_INTERNAL_ERROR,
    CODE_METHOD_NOT_ALLOWED,
    CODE_ROUTE_NOT_FOUND,
    CODE_VALIDATION_FAILED,
    ApiError,
    ApiErrorEnvelope,
    RaisedApiError,
    api_error_response,
    format_pydantic_message,
    scrub_pydantic_errors,
)
from vocal_analyzer.web.frontend_bundle import BUNDLE_DIR as STATIC_DIR
from vocal_analyzer.web.frontend_bundle import check_frontend_bundle, source_checkout_root
from vocal_analyzer.web.job_maintenance import (
    date_reruns_by_their_takes,
    finish_rerun_replacements,
    prune_errored_jobs,
    reconcile_abandoned_jobs,
)
from vocal_analyzer.web.jobs_api import jobs_router
from vocal_analyzer.web.practice_api import practice_router
from vocal_analyzer.web.realtime_api import REALTIME_WS_PATH, realtime_router
from vocal_analyzer.web.references_api import references_router
from vocal_analyzer.web.restore_recovery import settle_restore_journal
from vocal_analyzer.web.security import (
    HostAllowlistMiddleware,
    add_same_origin_write_guard,
    add_shared_secret_middleware,
    load_allowed_hosts,
    load_shared_secret,
    log_guard_posture,
    served_host_names,
)
from vocal_analyzer.web.sessions_api import sessions_router
from vocal_analyzer.web.transcript_api import transcript_router

# Vite's build.assetsDir: every file written there has a content hash in its name.
HASHED_ASSETS_DIR = "assets"
logger = logging.getLogger(__name__)
ERRORED_JOB_SWEEP_INTERVAL_SECONDS = 24 * 60 * 60
_ERRORED_JOB_SWEEP_TASK_STATE = "errored_job_sweep_task"
_ERRORED_JOB_SWEEP_STOP_STATE = "errored_job_sweep_stop"
_ERRORED_JOB_SWEEP_WORKER_STOP_STATE = "errored_job_sweep_worker_stop"
_CSP_AUTHORITY = re.compile(r"[a-zA-Z0-9.-]+(?::[0-9]+)?")
_SERVED_CSP = (
    "default-src 'self'; script-src 'self'; worker-src 'self'; "
    "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
    "media-src 'self' blob:; font-src 'self'; object-src 'none'; "
    "base-uri 'self'; frame-ancestors 'none'; form-action 'none'"
)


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
                "Periodic errored-job retention sweep failed; the next scheduled run will retry."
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
    task = asyncio.create_task(_run_periodic_errored_job_prune(stop, worker_stop, interval_seconds))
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
    """StaticFiles with explicit caching rules for the Vite bundle.

    Vite writes every file under ``assets/`` with a content hash in its name,
    so a changed file always gets a new URL; those are cached for a year and
    marked ``immutable``. Everything else (``index.html``, the service worker,
    the manifest, icons) keeps its URL across builds and is sent with
    ``no-cache``. Without ``Cache-Control``, browsers apply heuristic freshness
    and keep serving a stale shell across plain reloads; ``no-cache`` forces
    revalidation on every use, and the ETag/Last-Modified pair StaticFiles
    already sends turns those checks into 304 responses.
    """

    def file_response(
        self,
        full_path: str | PathLike[str],
        stat_result: os.stat_result,
        scope: Scope,
        status_code: int = 200,
    ) -> Response:
        response = super().file_response(full_path, stat_result, scope, status_code)
        if PurePath(self.get_path(scope)).parts[:1] == (HASHED_ASSETS_DIR,):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        else:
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


async def _http_exception_handler(request: Request, exc: StarletteHTTPException) -> Response:
    if not request.url.path.startswith("/api/"):
        return await http_exception_handler(request, exc)
    if exc.status_code == 404:
        error = ApiError(code=CODE_ROUTE_NOT_FOUND, message=str(exc.detail), status=404)
    elif exc.status_code == 405:
        error = ApiError(code=CODE_METHOD_NOT_ALLOWED, message=str(exc.detail), status=405)
    else:
        error = ApiError(code=CODE_HTTP_ERROR, message=str(exc.detail), status=exc.status_code)
    response = api_error_response(error)
    if exc.headers:
        response.headers.update(exc.headers)
    return response


async def _internal_exception_handler(request: Request, exc: Exception) -> Response:
    logger.error("Unhandled request error", exc_info=exc)
    response: Response
    if request.url.path.startswith("/api/"):
        response = api_error_response(
            ApiError(code=CODE_INTERNAL_ERROR, message="Internal Server Error", status=500)
        )
    else:
        response = PlainTextResponse("Internal Server Error", status_code=500)
    # ServerErrorMiddleware runs outside user middleware.
    response.headers["X-Content-Type-Options"] = "nosniff"
    _set_security_headers(request, response)
    return response


async def _add_nosniff(request: Request, call_next: RequestResponseEndpoint) -> Response:
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


def _set_security_headers(request: Request, response: Response) -> None:
    if "Content-Security-Policy" not in response.headers:
        # Only insert an authority valid in a CSP host source.
        # IPv6 literals use 'self' because CSP host sources cannot express them.
        authority = request.headers.get("host", "")
        connect = "connect-src 'self'"
        if _CSP_AUTHORITY.fullmatch(authority):
            scheme = "wss" if request.scope.get("scheme") == "https" else "ws"
            connect += f" {scheme}://{authority}/api/v1{REALTIME_WS_PATH}"
        response.headers["Content-Security-Policy"] = f"{_SERVED_CSP}; {connect}"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "microphone=(self), camera=(), geolocation=()"


async def _add_security_headers(request: Request, call_next: RequestResponseEndpoint) -> Response:
    response = await call_next(request)
    _set_security_headers(request, response)
    return response


def settle_goal_profile() -> None:
    """Settle an unchosen goal profile before the first upload (see goal_settlement)."""
    try:
        settle_unchosen_goal_profile(analysis_runtime._get_job_store().has_saved_session)
    except (OSError, sqlite3.Error):
        # The server still runs on the unsettled config; the next start retries.
        logger.exception("Failed to settle the unchosen goal profile on startup.")


def create_app(
    shared_secret: str | None = None,
    allowed_hosts: Iterable[str] | None = None,
    bind_host: str | None = None,
    *,
    job_store: JobStore | None = None,
    executor: Executor | None = None,
) -> FastAPI:
    """Create and configure the FastAPI application.

    Requests are served only for a loopback Host, ``bind_host`` when it is a specific
    address, and ``allowed_hosts`` (read from ``VOCAL_ALLOWED_HOSTS`` when omitted).
    ``shared_secret`` opts into remote-exposure hardening (see
    ``web.security``); when omitted it is read from ``VOCAL_WEB_SECRET``.
    Unset (the localhost default) leaves every route open and adds no
    request-path work. The resolved secret is stashed on ``app.state`` so the
    realtime WebSocket can gate its origin check on the same switch. The
    explicit parameter keeps tests from having to mutate process env.

    ``job_store`` and ``executor`` override the process defaults for this app.
    A supplied executor runs jobs in this process and shuts down with the app.
    The app drains its accepted jobs before releasing the data-root lock.
    """
    app = FastAPI(
        title="Vocal Analyzer",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    secret = shared_secret if shared_secret is not None else load_shared_secret()
    app.state.shared_secret = secret
    # Posture is logged unconditionally: a typo'd VOCAL_WEB_SECRET silently
    # disabling the guard must be visible in the serve log, not inferred.
    log_guard_posture(secret)
    if secret is not None:
        add_shared_secret_middleware(app, secret)
    add_same_origin_write_guard(app)
    app.middleware("http")(_add_nosniff)
    app.middleware("http")(_add_security_headers)
    analysis_resources = AnalysisResources(job_store, executor)
    app.add_middleware(analysis_runtime.AnalysisResourcesMiddleware, resources=analysis_resources)
    app.add_middleware(uploads.DisconnectRecorder)  # outside every @app.middleware layer
    # Added last, so it runs first: a request for another host reaches no other code.
    app.add_middleware(
        HostAllowlistMiddleware,
        allowed=served_host_names(
            load_allowed_hosts() if allowed_hosts is None else allowed_hosts, bind_host
        ),
    )
    app.add_exception_handler(
        StarletteHTTPException,
        _http_exception_handler,  # type: ignore[arg-type]
    )
    app.add_exception_handler(Exception, _internal_exception_handler)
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
    app.include_router(router, prefix="/api/v1", responses={500: {"model": ApiErrorEnvelope}})
    app.include_router(
        create_browser_errors_router(),
        prefix="/api/v1",
        responses={500: {"model": ApiErrorEnvelope}},
    )
    app.include_router(jobs_router, prefix="/api/v1", responses={500: {"model": ApiErrorEnvelope}})
    app.include_router(
        practice_router, prefix="/api/v1", responses={500: {"model": ApiErrorEnvelope}}
    )
    app.include_router(
        sessions_router, prefix="/api/v1", responses={500: {"model": ApiErrorEnvelope}}
    )
    app.include_router(
        references_router, prefix="/api/v1", responses={500: {"model": ApiErrorEnvelope}}
    )
    app.include_router(
        transcript_router, prefix="/api/v1", responses={500: {"model": ApiErrorEnvelope}}
    )
    app.include_router(
        backup_router, prefix="/api/v1", responses={500: {"model": ApiErrorEnvelope}}
    )
    app.include_router(
        benchmark_router, prefix="/api/v1/benchmarks", responses={500: {"model": ApiErrorEnvelope}}
    )
    app.include_router(realtime_router, prefix="/api/v1")

    def require_frontend_bundle() -> None:
        # Fail startup rather than answer every page request with a 500 (or
        # an outdated UI) when the gitignored bundle is missing or stale.
        check_frontend_bundle(STATIC_DIR, source_checkout_root())

    app.router.on_startup.append(require_frontend_bundle)

    def hold_server_lock() -> None:
        # Shared, so several servers may share a root; `migrate --rebuild-index`
        # takes it exclusive and refuses while any server holds it. Taken before
        # anything opens jobs.db, which a running rebuild is replacing.
        root = analysis_runtime.job_store_root()
        lock = try_lock_root(root, shared=True)
        if lock is None:
            raise RuntimeError(
                f"An index rebuild is running on {root}; start the server when it has finished"
            )
        app.state.server_lock = lock

    def release_server_lock() -> None:
        app.state.server_lock.close()

    app.router.on_startup.append(hold_server_lock)

    async def run_boot_sweeps() -> None:
        # Off the event loop like the periodic path: both sweeps do storage
        # scans and rmtrees, and a sync on_startup handler runs inline on the
        # loop. Reconcile runs first so any jobs it just flipped to ``error``
        # are freshly stamped and safe from the retention pass (#342); only
        # genuinely old errors go. A restore the process stopped in the middle of is
        # rolled back first, before its recordings can settle the goal or be reconciled.
        await asyncio.to_thread(settle_restore_journal, analysis_runtime._get_job_store())
        await asyncio.to_thread(settle_goal_profile)
        await asyncio.to_thread(reconcile_abandoned_jobs)
        await asyncio.to_thread(finish_rerun_replacements, analysis_runtime._get_job_store())
        await asyncio.to_thread(prune_errored_jobs)
        await asyncio.to_thread(date_reruns_by_their_takes)

    app.router.on_startup.append(run_boot_sweeps)
    # Long-lived PWA/tailnet deployments may not restart for weeks. Keep the
    # boot sweep above, then schedule the same idempotent sweep once per day.
    # One task serializes runs; shutdown joins it.
    app.router.on_startup.append(lambda: _start_periodic_errored_job_prune(app))

    async def stop_app_workers() -> None:
        await _stop_periodic_errored_job_prune(app)
        await asyncio.to_thread(analysis_resources.drain)

    app.router.on_shutdown.append(stop_app_workers)
    # Last, so the app's workers have stopped writing before a rebuild may start.
    app.router.on_shutdown.append(release_server_lock)
    # The docs router must land before the root StaticFiles mount below.
    # StaticFiles is mounted at ``/`` with ``html=True``, which would
    # otherwise swallow ``/docs`` requests and return a 404 from the
    # static filesystem instead of reaching the pre-rendered docs HTML.
    app.include_router(docs_router)
    app.mount(
        "/",
        RevalidatingStaticFiles(directory=str(STATIC_DIR), html=True, check_dir=False),
        name="static",
    )
    default_openapi = app.openapi

    def openapi() -> dict[str, Any]:
        schema = default_openapi()
        schema["components"]["schemas"]["ApiErrorEnvelope"] = ApiErrorEnvelope.model_json_schema()
        for path in schema["paths"].values():
            for operation in path.values():
                response = operation.get("responses", {}).get("422")
                if response is not None:
                    response["description"] = "Validation Error"
                    response["content"]["application/json"]["schema"] = {
                        "$ref": "#/components/schemas/ApiErrorEnvelope"
                    }
        return schema

    app.openapi = openapi  # type: ignore[method-assign]
    return app
