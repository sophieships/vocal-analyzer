"""API routes for local patient-reported outcome measures."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse
from pydantic import Field, field_validator

from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.prom.longitudinal import (
    AnalysisMetricPoint,
    analysis_point_from_result,
    build_prom_trend_report,
)
from vocal_analyzer.prom.tvq_mtf import (
    TVQ_MTF_ITEM_COUNT,
    TVQMtfResponse,
    tvq_mtf_instrument_metadata,
)
from vocal_analyzer.storage.jobs import (
    JobReadError,
)
from vocal_analyzer.storage.jobs import (
    UnsupportedSchemaVersionError as JobSchemaVersionError,
)
from vocal_analyzer.storage.prom import (
    PromStorageError,
    PromStore,
    UnsupportedPromSchemaVersionError,
)
from vocal_analyzer.web import api as web_api
from vocal_analyzer.web.dto._base import BaseDTO
from vocal_analyzer.web.errors import (
    CODE_PROM_STORAGE_FAILED,
    CODE_SCHEMA_UNSUPPORTED,
    CODE_VALIDATION_FAILED,
    ApiError,
    api_error_response,
)

logger = logging.getLogger(__name__)

prom_router = APIRouter()
_prom_store: PromStore | None = None


class TVQMtfResponseCreate(BaseDTO):
    """Request body for one completed TVQ-MtF response row."""

    responses: list[int] = Field(min_length=TVQ_MTF_ITEM_COUNT, max_length=TVQ_MTF_ITEM_COUNT)
    created_at: str | None = Field(default=None, max_length=80)
    notes: str | None = Field(default=None, max_length=500)
    linked_job_id: str | None = Field(default=None, max_length=128)

    @field_validator("responses")
    @classmethod
    def _validate_responses(cls, values: list[int]) -> list[int]:
        try:
            TVQMtfResponse(
                id="validation",
                created_at="2026-01-01T00:00:00+00:00",
                responses=tuple(values),
            )
        except ValueError as exc:
            raise ValueError(str(exc)) from exc
        return values


def _get_prom_store() -> PromStore:
    global _prom_store
    if _prom_store is None:
        _prom_store = PromStore()
    return _prom_store


def _storage_error_response(exc: PromStorageError) -> JSONResponse:
    logger.exception("PROM storage operation failed.")
    return api_error_response(
        ApiError(
            code=CODE_PROM_STORAGE_FAILED,
            message="PROM storage operation failed.",
            status=500,
            details={"reason": str(exc)},
        )
    )


def _unsupported_schema_response(exc: UnsupportedPromSchemaVersionError) -> JSONResponse:
    return api_error_response(
        ApiError(
            code=CODE_SCHEMA_UNSUPPORTED,
            message=(
                "PROM storage uses an unsupported schema version "
                f"{exc.found!r}; expected {exc.expected!r}."
            ),
            status=500,
            details={"found": exc.found, "expected": exc.expected},
        )
    )


@prom_router.get("/prom/tvq-mtf")
async def get_tvq_mtf_instrument() -> JSONResponse:
    """Return TVQ-MtF scoring metadata."""
    return JSONResponse(tvq_mtf_instrument_metadata())


@prom_router.post("/prom/tvq-mtf/responses")
async def create_tvq_mtf_response(payload: TVQMtfResponseCreate) -> JSONResponse:
    """Save one local TVQ-MtF response row."""
    try:
        response = _get_prom_store().create_tvq_mtf_response(
            responses=tuple(payload.responses),
            created_at=payload.created_at,
            notes=payload.notes,
            linked_job_id=payload.linked_job_id,
        )
    except ValueError as exc:
        return api_error_response(
            ApiError(
                code=CODE_VALIDATION_FAILED,
                message=str(exc),
                status=422,
            )
        )
    except PromStorageError as exc:
        return _storage_error_response(exc)
    return JSONResponse(response.to_dict(), status_code=201)


@prom_router.get("/prom/tvq-mtf/responses")
async def list_tvq_mtf_responses(
    limit: int = Query(default=50, ge=1, le=500),
) -> JSONResponse:
    """List local TVQ-MtF responses, newest first."""
    try:
        rows = _get_prom_store().list_tvq_mtf_responses(limit=limit)
    except UnsupportedPromSchemaVersionError as exc:
        return _unsupported_schema_response(exc)
    except PromStorageError as exc:
        return _storage_error_response(exc)
    return JSONResponse(
        {
            "schema_version": "tvq-mtf-response-list-v1",
            "items": [row.to_dict() for row in rows],
        }
    )


@prom_router.get("/prom/tvq-mtf/trends")
async def get_tvq_mtf_trends(
    limit: int = Query(default=100, ge=1, le=500),
    analysis_limit: int = Query(default=200, ge=1, le=500),
    max_pairing_days: int = Query(default=30, ge=0, le=3650),
) -> JSONResponse:
    """Return PROM trajectory plus descriptive acoustic/perceptual correlations."""
    try:
        responses = _get_prom_store().list_tvq_mtf_responses(limit=limit)
    except UnsupportedPromSchemaVersionError as exc:
        return _unsupported_schema_response(exc)
    except PromStorageError as exc:
        return _storage_error_response(exc)
    try:
        analysis_points = _recent_analysis_points(limit=analysis_limit)
    except JobSchemaVersionError as exc:
        return api_error_response(
            ApiError(
                code=CODE_SCHEMA_UNSUPPORTED,
                message=(
                    "Analysis history uses an unsupported schema version "
                    f"{exc.found!r}; expected {exc.expected!r}."
                ),
                status=500,
                details={"found": exc.found, "expected": exc.expected},
            )
        )
    except (JobReadError, OSError) as exc:
        logger.exception("Failed to read analysis history for PROM trends.")
        return api_error_response(
            ApiError(
                code=CODE_PROM_STORAGE_FAILED,
                message="Failed to read analysis history for PROM trends.",
                status=500,
                details={"reason": str(exc)},
            )
        )
    return JSONResponse(
        build_prom_trend_report(
            responses=responses,
            analysis_points=analysis_points,
            max_pairing_days=max_pairing_days,
        )
    )


def _recent_analysis_points(*, limit: int) -> list[AnalysisMetricPoint]:
    jobs, _ = web_api._get_job_store().list(kind="analyze", status="done", limit=limit)
    points: list[AnalysisMetricPoint] = []
    for job in jobs:
        if job.result is None:
            continue
        analysis_payload = job.result.get("analysis")
        if not isinstance(analysis_payload, dict):
            continue
        try:
            result = AnalysisResult.from_dict(analysis_payload)
        except (KeyError, TypeError, ValueError):
            logger.warning(
                "Skipping malformed analysis %s for PROM trends.",
                job.id,
                exc_info=True,
            )
            continue
        points.append(
            analysis_point_from_result(
                job_id=job.id,
                created_at=job.created_at,
                result=result,
            )
        )
    return points
