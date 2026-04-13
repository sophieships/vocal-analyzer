"""FastAPI application factory for the vocal-analyzer web frontend."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from vocal_analyzer.web.api import router
from vocal_analyzer.web.benchmark_api import benchmark_router

STATIC_DIR = Path(__file__).parent / "static"


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    app = FastAPI(title="Vocal Analyzer", version="0.1.0")
    app.include_router(router, prefix="/api")
    app.include_router(benchmark_router, prefix="/api/benchmarks")
    app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
    return app
