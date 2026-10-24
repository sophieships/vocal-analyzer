"""Size of the analysis thread pool, read from the environment at import."""

from __future__ import annotations

import logging
import os
from typing import Final

logger = logging.getLogger(__name__)

ANALYSIS_WORKERS_ENV_VAR: Final[str] = "VOCAL_ANALYZER_ANALYSIS_WORKERS"
DEFAULT_ANALYSIS_WORKERS: Final[int] = 2


def resolve_analysis_workers() -> int:
    """Resolve the analysis thread-pool size from the environment.

    Both uploaded jobs and (later) finalized realtime sessions submit
    analysis to this shared pool, so a deployment expecting concurrent
    live + upload use can raise the worker count via
    ``VOCAL_ANALYZER_ANALYSIS_WORKERS``. Unset, non-integer, or
    non-positive values fall back to ``DEFAULT_ANALYSIS_WORKERS`` rather
    than failing import.
    """
    raw = os.environ.get(ANALYSIS_WORKERS_ENV_VAR, "").strip()
    if not raw:
        return DEFAULT_ANALYSIS_WORKERS
    try:
        workers = int(raw)
    except ValueError:
        logger.warning(
            "Ignoring invalid %s=%r; expected a positive integer.",
            ANALYSIS_WORKERS_ENV_VAR,
            raw,
        )
        return DEFAULT_ANALYSIS_WORKERS
    if workers < 1:
        logger.warning(
            "Ignoring %s=%r; worker count must be >= 1.",
            ANALYSIS_WORKERS_ENV_VAR,
            raw,
        )
        return DEFAULT_ANALYSIS_WORKERS
    return workers
