"""REST API routes for the vocal-analyzer web frontend."""

from __future__ import annotations

import asyncio
import logging
import tempfile
from contextlib import suppress
from pathlib import Path

from fastapi import APIRouter, Form, UploadFile
from starlette.responses import Response

from vocal_analyzer.engine.audio import (
    AudioLoadError,
    AudioTooShortError,
    UnusableAudioError,
)
from vocal_analyzer.engine.install_hints import (
    SPEAKER_SIMILARITY_INSTALL_HINT,
    WESPEAKER_MODEL_HINT,
)
from vocal_analyzer.engine.neural.speaker_embedding import (
    AudioTooShortError as EmbeddingAudioTooShortError,
)
from vocal_analyzer.engine.neural.speaker_embedding import (
    EmbeddingUnusableError,
    InferenceFailedError,
)
from vocal_analyzer.enrollment import (
    EnrollmentModelMissingError,
    NeuralUnavailableError,
    enroll_from_audio,
)
from vocal_analyzer.models.speaker import sanitize_name
from vocal_analyzer.storage.enrollments import (
    delete_enrollment,
    list_enrollments,
)
from vocal_analyzer.web import uploads
from vocal_analyzer.web.audio_policy import require_audio_suffix
from vocal_analyzer.web.dto.reference import ReferenceList, ReferenceView
from vocal_analyzer.web.errors import (
    CODE_AUDIO_SAVE_FAILED,
    CODE_INVALID_NAME,
    CODE_NEURAL_UNAVAILABLE,
    CODE_REFERENCE_EXISTS,
    CODE_REFERENCE_NOT_FOUND,
    CODE_UPLOAD_TOO_LARGE,
    CODE_VALIDATION_FAILED,
    TOO_LARGE_RESPONSES,
    WRITE_GUARD_RESPONSES,
    ApiError,
    ApiErrorEnvelope,
    RaisedApiError,
)

references_router = APIRouter()
logger = logging.getLogger(__name__)


@references_router.get("/speaker-references", response_model=ReferenceList)
async def get_speaker_references() -> ReferenceList:
    """List enrolled speaker references for the analyze form.

    The web UI reads this to populate the optional reference selector.
    Reference enrollment is handled separately from the analyze upload
    flow. An empty list means the selector stays hidden in the UI.
    """
    return await list_references()


@references_router.get("/references", response_model=ReferenceList)
async def list_references() -> ReferenceList:
    """List enrolled speaker references."""
    payload = ReferenceList(
        references=tuple(
            ReferenceView.from_enrollment(enrollment) for enrollment in list_enrollments()
        ),
    )
    return payload


@references_router.post(
    "/references",
    response_model=ReferenceView,
    status_code=201,
    responses={
        400: {"model": ApiErrorEnvelope},
        **WRITE_GUARD_RESPONSES,
        409: {"model": ApiErrorEnvelope},
        **TOO_LARGE_RESPONSES,
        503: {"model": ApiErrorEnvelope},
    },
)
async def create_reference(
    file: UploadFile,
    name: str = Form(...),
) -> ReferenceView:
    """Create a speaker reference enrollment from uploaded audio."""
    try:
        normalized_name = sanitize_name(name)
    except ValueError as exc:
        raise RaisedApiError(
            ApiError(code=CODE_INVALID_NAME, message=str(exc), status=422),
        ) from exc
    enrollments = await asyncio.to_thread(list_enrollments)
    if any(enrollment.name == normalized_name for enrollment in enrollments):
        raise RaisedApiError(
            ApiError(
                code=CODE_REFERENCE_EXISTS,
                message=f"Reference {normalized_name!r} already exists.",
                status=409,
            ),
        )

    filename = Path(file.filename or "reference.wav").name
    require_audio_suffix(filename)
    # A directory per upload lets the saved file keep the user's filename, so
    # loader errors name the file the user picked.
    upload_dir = Path(tempfile.mkdtemp(dir=uploads.upload_dir))
    audio_path = upload_dir / filename
    try:
        return await _enroll_upload(file, audio_path, normalized_name)
    finally:
        await asyncio.to_thread(_discard_reference_upload, audio_path)


def _discard_reference_upload(audio_path: Path) -> None:
    uploads.safe_unlink(audio_path)
    with suppress(OSError):
        audio_path.parent.rmdir()


async def _enroll_upload(file: UploadFile, audio_path: Path, name: str) -> ReferenceView:
    try:
        upload_too_large = await uploads.save_bounded_upload(file, audio_path)
    except OSError as exc:
        logger.exception("Failed to save uploaded reference audio.")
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
        raise RaisedApiError(
            ApiError(
                code=CODE_UPLOAD_TOO_LARGE,
                message="Upload exceeds 500 MB limit",
                status=413,
            ),
        )

    try:
        # WeSpeaker ONNX model load + inference is seconds of CPU; run it in a
        # worker thread so it never blocks the event loop (realtime WS/SSE).
        enrollment = await asyncio.to_thread(enroll_from_audio, audio_path, name=name)
    except NeuralUnavailableError as exc:
        raise RaisedApiError(
            ApiError(
                code=CODE_NEURAL_UNAVAILABLE,
                message=str(exc),
                status=503,
                details={"install_hint": SPEAKER_SIMILARITY_INSTALL_HINT},
            ),
        ) from exc
    except (
        AudioLoadError,
        AudioTooShortError,
        UnusableAudioError,
        EmbeddingAudioTooShortError,
        EmbeddingUnusableError,
    ) as exc:
        raise RaisedApiError(
            ApiError(code=CODE_VALIDATION_FAILED, message=str(exc), status=422),
        ) from exc
    except InferenceFailedError as exc:
        raise RaisedApiError(
            ApiError(code=CODE_NEURAL_UNAVAILABLE, message=str(exc), status=503),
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
                details={"install_hint": WESPEAKER_MODEL_HINT},
            ),
        ) from exc

    return ReferenceView.from_enrollment(enrollment)


@references_router.delete(
    "/references/{name}",
    status_code=204,
    responses={
        204: {"description": "Deleted"},
        **WRITE_GUARD_RESPONSES,
        404: {"model": ApiErrorEnvelope},
    },
)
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
