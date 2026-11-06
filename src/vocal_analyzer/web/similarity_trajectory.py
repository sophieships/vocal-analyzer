"""Similarity trajectory: saved-session embeddings scored against a reference.

Serves ``GET /sessions/similarity-trajectory`` (see ``sessions_api``). Raw
embeddings stay in their private sidecars; only cosine scores and descriptive
metadata leave this module.
"""

from __future__ import annotations

import logging

import numpy as np

from vocal_analyzer.engine.neural.manifest import WESPEAKER_EMBEDDING_IDENTITY
from vocal_analyzer.engine.neural.speaker_similarity import cosine_similarity
from vocal_analyzer.models.speaker import sanitize_name
from vocal_analyzer.storage.enrollments import (
    EnrollmentNotFoundError,
    load_enrollment,
)
from vocal_analyzer.storage.job_rows import SessionHeadline
from vocal_analyzer.storage.job_rows import UnsupportedSchemaVersionError as JobSchemaError
from vocal_analyzer.storage.session_embeddings import SessionEmbedding, load_session_embedding
from vocal_analyzer.web import analysis_runtime, session_embedding_sidecar
from vocal_analyzer.web.dto.similarity_trajectory import (
    SimilarityTrajectoryPointView,
    SimilarityTrajectoryReferenceView,
    SimilarityTrajectoryView,
)
from vocal_analyzer.web.errors import (
    CODE_EMBEDDING_MODEL_MISMATCH,
    CODE_INVALID_NAME,
    CODE_REFERENCE_NOT_FOUND,
    CODE_SESSION_READ_FAILED,
    ApiError,
    RaisedApiError,
)

logger = logging.getLogger(__name__)


def _load_trajectory_sessions() -> list[SessionHeadline]:
    """Load saved-session headlines in chronological order."""
    sessions: list[SessionHeadline] = []
    cursor: str | None = None
    try:
        while True:
            page, next_cursor = analysis_runtime._get_job_store().list_session_headlines(
                kind="analyze",
                status="done",
                label_set=True,
                limit=500,
                cursor=cursor,
                skip_read_errors=True,
            )
            sessions.extend(page)
            if next_cursor is None:
                break
            cursor = next_cursor
    except (JobSchemaError, ValueError, OSError) as exc:
        logger.exception("Failed to list sessions for similarity trajectory.")
        raise RaisedApiError(
            ApiError(
                code=CODE_SESSION_READ_FAILED,
                message="Failed to load the similarity trajectory.",
                status=500,
            ),
        ) from exc
    return list(reversed(sessions))


def _read_session_embeddings(
    sessions: list[SessionHeadline],
) -> tuple[list[tuple[SessionHeadline, SessionEmbedding]], int]:
    """Read current-identity private sidecars, counting every other session.

    A sidecar missing because its save failed is recomputed first. Absent,
    malformed, legacy (schema 1) and other-identity sidecars all count as
    unavailable.
    """
    store = analysis_runtime._get_job_store()
    available: list[tuple[SessionHeadline, SessionEmbedding]] = []
    unavailable = 0
    for session in sessions:
        path = store.session_embedding_path(session.id)
        try:
            embedding = load_session_embedding(path)
        except FileNotFoundError:
            # A session whose vector save failed gets it recomputed here.
            if not session_embedding_sidecar.recompute_speaker_vector(store, session.id):
                unavailable += 1
                continue
            embedding = load_session_embedding(path)
        except (OSError, TypeError, ValueError):
            unavailable += 1
            logger.warning(
                "Skipping unreadable session embedding for %s.",
                session.id,
                exc_info=True,
            )
            continue
        if embedding.identity != WESPEAKER_EMBEDDING_IDENTITY:
            unavailable += 1
            continue
        available.append((session, embedding))
    return available, unavailable


def _named_trajectory_reference(
    name: str,
) -> tuple[np.ndarray, SimilarityTrajectoryReferenceView]:
    try:
        normalized_name = sanitize_name(name)
    except ValueError as exc:
        raise RaisedApiError(
            ApiError(code=CODE_INVALID_NAME, message=str(exc), status=422),
        ) from exc
    try:
        enrollment = load_enrollment(normalized_name)
    except EnrollmentNotFoundError as exc:
        raise RaisedApiError(
            ApiError(
                code=CODE_REFERENCE_NOT_FOUND,
                message="Reference not found",
                status=404,
            ),
        ) from exc
    except (OSError, TypeError, ValueError, KeyError) as exc:
        logger.exception("Failed to load speaker reference %s.", normalized_name)
        raise RaisedApiError(
            ApiError(
                code=CODE_SESSION_READ_FAILED,
                message="Failed to load the similarity trajectory.",
                status=500,
            ),
        ) from exc
    if enrollment.identity != WESPEAKER_EMBEDDING_IDENTITY:
        raise RaisedApiError(
            ApiError(
                code=CODE_EMBEDDING_MODEL_MISMATCH,
                message=(
                    "This reference was enrolled with a different speaker model. "
                    "Enroll it again to compare sessions with it."
                ),
                status=409,
            ),
        )
    return (
        np.asarray(enrollment.embedding, dtype=np.float64),
        SimilarityTrajectoryReferenceView(
            kind="speaker_reference",
            id=enrollment.name,
            label=enrollment.name,
            created_at=enrollment.created_at,
            embedding_model_name=enrollment.embedding_model_name,
            embedding_model_version=enrollment.embedding_model_version,
        ),
    )


def _earliest_current_model_reference(
    available: list[tuple[SessionHeadline, SessionEmbedding]],
) -> tuple[np.ndarray, SimilarityTrajectoryReferenceView] | None:
    """Anchor on the earliest session of the current-identity cohort.

    ``available`` holds only current-identity sidecars, oldest first.
    """
    if not available:
        return None
    session, embedding = available[0]
    return (
        np.asarray(embedding.embedding, dtype=np.float64),
        SimilarityTrajectoryReferenceView(
            kind="earliest_session",
            id=session.id,
            label=session.label or session.filename or "Earliest session",
            created_at=session.created_at,
            embedding_model_name=embedding.model_name,
            embedding_model_version=embedding.model_version,
        ),
    )


def build_similarity_trajectory(reference: str) -> SimilarityTrajectoryView:
    """Score current-identity session embeddings against the selected reference."""
    sessions = _load_trajectory_sessions()
    available, unavailable = _read_session_embeddings(sessions)

    selected = (
        _earliest_current_model_reference(available)
        if reference == "earliest"
        else _named_trajectory_reference(reference)
    )
    if selected is None:
        return SimilarityTrajectoryView(
            reference=None,
            points=(),
            unavailable_session_count=unavailable,
        )
    reference_vector, reference_view = selected

    points: list[SimilarityTrajectoryPointView] = []
    for session, embedding in available:
        try:
            score = cosine_similarity(
                reference_vector,
                np.asarray(embedding.embedding, dtype=np.float64),
            )
        except ValueError:
            unavailable += 1
            logger.warning(
                "Skipping incompatible session embedding for %s.",
                session.id,
                exc_info=True,
            )
            continue
        points.append(
            SimilarityTrajectoryPointView(
                session_id=session.id,
                label=session.label or session.filename or "Saved session",
                timestamp=session.created_at,
                similarity=score,
            )
        )

    return SimilarityTrajectoryView(
        reference=reference_view,
        points=tuple(points),
        unavailable_session_count=unavailable,
    )
