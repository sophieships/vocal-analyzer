"""REST API routes for the vocal-analyzer web frontend."""

from __future__ import annotations

import logging
import uuid
from pathlib import Path

from fastapi import APIRouter, Form, UploadFile
from fastapi.responses import JSONResponse
from starlette.responses import Response

from vocal_analyzer.cli.enrollment_cmd import (
    EnrollmentModelMissingError,
    NeuralUnavailableError,
    enroll_from_audio,
)
from vocal_analyzer.storage.enrollments import (
    delete_enrollment,
    list_enrollments,
    sanitize_name,
)
from vocal_analyzer.web import analysis_runtime
from vocal_analyzer.web.dto.reference import ReferenceList, ReferenceView
from vocal_analyzer.web.errors import (
    CODE_AUDIO_SAVE_FAILED,
    CODE_INVALID_NAME,
    CODE_NEURAL_UNAVAILABLE,
    CODE_REFERENCE_EXISTS,
    CODE_REFERENCE_NOT_FOUND,
    CODE_UPLOAD_TOO_LARGE,
    ApiError,
    RaisedApiError,
)

router = APIRouter()
logger = logging.getLogger(__name__)

references_router = APIRouter()
logger = logging.getLogger(__name__)


@references_router.get("/speaker-references")
async def get_speaker_references() -> JSONResponse:
    """List enrolled speaker references for the analyze form.

    The web UI reads this to populate the optional reference selector.
    Reference enrollment is handled separately from the analyze upload
    flow. An empty list means the selector stays hidden in the UI.
    """
    return await list_references()


@references_router.get("/references")
async def list_references() -> JSONResponse:
    """List enrolled speaker references."""
    payload = ReferenceList(
        references=tuple(
            ReferenceView.from_enrollment(enrollment) for enrollment in list_enrollments()
        ),
    )
    return JSONResponse(payload.model_dump(mode="json"))


@references_router.post("/references")
async def create_reference(
    file: UploadFile,
    name: str = Form(...),
) -> JSONResponse:
    """Create a speaker reference enrollment from uploaded audio."""
    try:
        normalized_name = sanitize_name(name)
    except ValueError as exc:
        raise RaisedApiError(
            ApiError(code=CODE_INVALID_NAME, message=str(exc), status=422),
        ) from exc
    if any(enrollment.name == normalized_name for enrollment in list_enrollments()):
        raise RaisedApiError(
            ApiError(
                code=CODE_REFERENCE_EXISTS,
                message=f"Reference {normalized_name!r} already exists.",
                status=409,
            ),
        )

    filename = Path(file.filename or "reference.wav").name
    audio_path = analysis_runtime._upload_dir / f"reference_{uuid.uuid4().hex}_{filename}"
    try:
        upload_too_large = await analysis_runtime._save_bounded_upload(file, audio_path)
    except OSError as exc:
        logger.exception("Failed to save uploaded reference audio.")
        analysis_runtime._safe_unlink(audio_path)
        raise RaisedApiError(
            ApiError(
                code=CODE_AUDIO_SAVE_FAILED,
                message="Failed to save uploaded audio.",
                status=500,
            ),
        ) from exc
    finally:
        await file.close()

    if upload_too_large:
        analysis_runtime._safe_unlink(audio_path)
        raise RaisedApiError(
            ApiError(
                code=CODE_UPLOAD_TOO_LARGE,
                message="Upload exceeds 500 MB limit",
                status=413,
            ),
        )

    try:
        enrollment = enroll_from_audio(audio_path, name=normalized_name)
    except NeuralUnavailableError as exc:
        raise RaisedApiError(
            ApiError(
                code=CODE_NEURAL_UNAVAILABLE,
                message=str(exc),
                status=503,
                details={"install_hint": "uv sync --extra neural"},
            ),
        ) from exc
    except ValueError as exc:
        raise RaisedApiError(
            ApiError(code=CODE_INVALID_NAME, message=str(exc), status=422),
        ) from exc
    except (EnrollmentModelMissingError, FileNotFoundError) as exc:
        raise RaisedApiError(
            ApiError(
                code=CODE_NEURAL_UNAVAILABLE,
                message=str(exc),
                status=503,
                details={"install_hint": "uv sync --extra neural"},
            ),
        ) from exc
    finally:
        analysis_runtime._safe_unlink(audio_path)

    return JSONResponse(
        ReferenceView.from_enrollment(enrollment).model_dump(mode="json"),
        status_code=201,
    )


@references_router.delete("/references/{name}")
async def delete_reference(name: str) -> Response:
    """Delete a speaker reference enrollment."""
    try:
        normalized_name = sanitize_name(name)
    except ValueError as exc:
        raise RaisedApiError(
            ApiError(code=CODE_INVALID_NAME, message=str(exc), status=422),
        ) from exc
    if not delete_enrollment(normalized_name):
        raise RaisedApiError(
            ApiError(
                code=CODE_REFERENCE_NOT_FOUND,
                message="Reference not found",
                status=404,
            ),
        )
    return Response(status_code=204)
