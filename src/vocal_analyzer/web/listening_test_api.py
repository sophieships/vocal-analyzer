"""API routes for local blind listening-test data collection."""

from __future__ import annotations

import logging
import mimetypes
from pathlib import Path
from typing import Any, Final

from fastapi import APIRouter
from fastapi.responses import FileResponse, JSONResponse
from pydantic import Field, field_validator

from vocal_analyzer.storage.listening_tests import (
    DEFAULT_COMMUNITY_BALANCE_METADATA_KEY,
    DEFAULT_COMMUNITY_MAX_RATING_TRIALS,
    DEFAULT_COMMUNITY_SESSIONS_PER_DAY,
    DEFAULT_CONSENT_VERSION,
    RATER_GROUPS,
    RATING_RESPONSES,
    SCHEMA_VERSION,
    AttentionCheckFailedError,
    DuplicateRatingError,
    ListeningSession,
    ListeningTestStore,
    SessionNotFoundError,
    SessionRateLimitError,
    StimulusManifestError,
    TrialNotFoundError,
    UnsupportedSchemaVersionError,
)
from vocal_analyzer.web.dto._base import BaseDTO
from vocal_analyzer.web.errors import (
    CODE_CONSENT_REQUIRED,
    CODE_LISTENING_ATTENTION_CHECK_FAILED,
    CODE_LISTENING_RATE_LIMITED,
    CODE_LISTENING_RATING_EXISTS,
    CODE_LISTENING_SESSION_NOT_FOUND,
    CODE_LISTENING_TEST_NO_STIMULI,
    CODE_LISTENING_TEST_STORAGE_FAILED,
    CODE_LISTENING_TRIAL_NOT_FOUND,
    CODE_SCHEMA_UNSUPPORTED,
    CODE_VALIDATION_FAILED,
    ApiError,
    api_error_response,
)

logger = logging.getLogger(__name__)

listening_test_router = APIRouter()
_listening_store: ListeningTestStore | None = None
CONSENT_VERSION: Final[str] = DEFAULT_CONSENT_VERSION


class ListeningSessionCreate(BaseDTO):
    """Request body for starting a consented listening-test session."""

    consented: bool
    consent_version: str = Field(default=CONSENT_VERSION, min_length=1, max_length=80)
    rater_group: str | None = Field(default=None, max_length=32)
    participant_token: str | None = Field(default=None, max_length=128)
    randomization_seed: str | None = Field(default=None, max_length=128)

    @field_validator("rater_group")
    @classmethod
    def _validate_rater_group(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        value = value.strip()
        if value not in RATER_GROUPS:
            raise ValueError(
                "rater_group must be one of: " + ", ".join(sorted(RATER_GROUPS))
            )
        return value


class CommunityListeningSessionCreate(BaseDTO):
    """Request body for an opt-in community validation listening task."""

    consented: bool
    consent_version: str = Field(default=CONSENT_VERSION, min_length=1, max_length=80)
    rater_group: str | None = Field(default=None, max_length=32)
    participant_token: str = Field(min_length=16, max_length=128)
    randomization_seed: str | None = Field(default=None, max_length=128)
    max_rating_trials: int = Field(
        default=DEFAULT_COMMUNITY_MAX_RATING_TRIALS,
        ge=1,
        le=64,
    )

    @field_validator("rater_group")
    @classmethod
    def _validate_rater_group(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        value = value.strip()
        if value not in RATER_GROUPS:
            raise ValueError(
                "rater_group must be one of: " + ", ".join(sorted(RATER_GROUPS))
            )
        return value


class ListeningRatingCreate(BaseDTO):
    """Request body for one listening-test trial rating."""

    perceived_gender: str
    confidence: int = Field(ge=1, le=5)
    reaction_time_ms: int | None = Field(default=None, ge=0, le=3_600_000)

    @field_validator("perceived_gender")
    @classmethod
    def _validate_perceived_gender(cls, value: str) -> str:
        if value not in RATING_RESPONSES:
            raise ValueError(
                "perceived_gender must be one of: "
                + ", ".join(sorted(RATING_RESPONSES))
            )
        return value


def _get_listening_store() -> ListeningTestStore:
    global _listening_store
    if _listening_store is None:
        _listening_store = ListeningTestStore()
    return _listening_store


def _blind_session_payload(session: ListeningSession) -> dict[str, Any]:
    rated = set(session.rated_trial_ids)
    calibration_count = sum(1 for trial in session.trials if trial.kind == "calibration")
    return {
        "schema_version": SCHEMA_VERSION,
        "session_id": session.id,
        "consent_version": session.consent_version,
        "rater_group": session.rater_group,
        "collection_mode": session.collection_mode,
        "trial_count": len(session.trials),
        "rated_count": len(rated),
        "calibration_count": calibration_count,
        "attention_failed": bool(session.attention_failures),
        "completed_at": session.completed_at,
        "max_rating_trials": session.max_rating_trials,
        "trials": [
            {
                "trial_id": trial.id,
                "position": trial.position,
                "kind": "calibration" if trial.kind == "calibration" else "trial",
                "rated": trial.id in rated,
                "audio_url": (
                    f"/api/v1/listening-tests/sessions/{session.id}"
                    f"/trials/{trial.id}/audio"
                ),
            }
            for trial in session.trials
        ],
    }


def _manifest_error_response(exc: StimulusManifestError) -> JSONResponse:
    message = str(exc)
    if message.startswith("No listening-test stimuli are configured"):
        return api_error_response(
            ApiError(
                code=CODE_LISTENING_TEST_NO_STIMULI,
                message=message,
                status=409,
            )
        )
    logger.exception("Listening-test stimulus manifest is invalid.")
    return api_error_response(
        ApiError(
            code=CODE_LISTENING_TEST_STORAGE_FAILED,
            message="Listening-test stimulus manifest is invalid.",
            status=500,
            details={"reason": message},
        )
    )


def _unsupported_schema_response(exc: UnsupportedSchemaVersionError) -> JSONResponse:
    return api_error_response(
        ApiError(
            code=CODE_SCHEMA_UNSUPPORTED,
            message=(
                "Listening-test storage uses an unsupported schema version "
                f"{exc.found!r}; expected {exc.expected!r}."
            ),
            status=500,
            details={"found": exc.found, "expected": exc.expected},
        )
    )


@listening_test_router.get("/listening-tests/stimuli")
async def get_listening_test_stimulus_summary() -> JSONResponse:
    """Return public counts for the locally configured stimulus manifest."""
    try:
        summary = _get_listening_store().stimulus_summary()
    except UnsupportedSchemaVersionError as exc:
        return _unsupported_schema_response(exc)
    except StimulusManifestError as exc:
        return _manifest_error_response(exc)
    return JSONResponse(
        {
            "schema_version": SCHEMA_VERSION,
            "consent_version": CONSENT_VERSION,
            "stimulus_count": summary["stimulus_count"],
            "rating_count": summary["rating_count"] + summary["attention_check_count"],
            "calibration_count": summary["calibration_count"],
        }
    )


@listening_test_router.get("/listening-tests/community/status")
async def get_community_validation_status() -> JSONResponse:
    """Return public availability metadata for opt-in validation tasks."""
    try:
        summary = _get_listening_store().stimulus_summary()
    except UnsupportedSchemaVersionError as exc:
        return _unsupported_schema_response(exc)
    except StimulusManifestError as exc:
        return _manifest_error_response(exc)
    return JSONResponse(
        {
            "schema_version": SCHEMA_VERSION,
            "consent_version": CONSENT_VERSION,
            "available": summary["rating_count"] > 0,
            "rating_count": summary["rating_count"],
            "calibration_count": summary["calibration_count"],
            "default_max_rating_trials": DEFAULT_COMMUNITY_MAX_RATING_TRIALS,
            "sessions_per_day": DEFAULT_COMMUNITY_SESSIONS_PER_DAY,
            "balance_by_metadata_key": DEFAULT_COMMUNITY_BALANCE_METADATA_KEY,
        }
    )


@listening_test_router.post("/listening-tests/sessions")
async def create_listening_test_session(
    payload: ListeningSessionCreate,
) -> JSONResponse:
    """Create a consented randomized blind listening-test session."""
    if not payload.consented:
        return api_error_response(
            ApiError(
                code=CODE_CONSENT_REQUIRED,
                message="Consent is required before starting a listening test.",
                status=422,
            )
        )
    try:
        session = _get_listening_store().create_session(
            consent_version=payload.consent_version,
            rater_group=payload.rater_group,
            participant_token=payload.participant_token,
            randomization_seed=payload.randomization_seed,
            collection_mode="research",
        )
    except UnsupportedSchemaVersionError as exc:
        return _unsupported_schema_response(exc)
    except StimulusManifestError as exc:
        return _manifest_error_response(exc)
    except ValueError as exc:
        return api_error_response(
            ApiError(
                code=CODE_VALIDATION_FAILED,
                message=str(exc),
                status=422,
            )
        )
    return JSONResponse(_blind_session_payload(session), status_code=201)


@listening_test_router.post("/listening-tests/community/sessions")
async def create_community_validation_session(
    payload: CommunityListeningSessionCreate,
) -> JSONResponse:
    """Create a short opt-in validation task with local rate limiting."""
    if not payload.consented:
        return api_error_response(
            ApiError(
                code=CODE_CONSENT_REQUIRED,
                message="Consent is required before starting a validation task.",
                status=422,
            )
        )
    try:
        session = _get_listening_store().create_session(
            consent_version=payload.consent_version,
            rater_group=payload.rater_group,
            participant_token=payload.participant_token,
            randomization_seed=payload.randomization_seed,
            collection_mode="community_validation",
            max_rating_trials=payload.max_rating_trials,
            balance_by_metadata_key=DEFAULT_COMMUNITY_BALANCE_METADATA_KEY,
            max_sessions_per_day=DEFAULT_COMMUNITY_SESSIONS_PER_DAY,
        )
    except SessionRateLimitError as exc:
        return api_error_response(
            ApiError(
                code=CODE_LISTENING_RATE_LIMITED,
                message=str(exc),
                status=429,
            )
        )
    except UnsupportedSchemaVersionError as exc:
        return _unsupported_schema_response(exc)
    except StimulusManifestError as exc:
        return _manifest_error_response(exc)
    except ValueError as exc:
        return api_error_response(
            ApiError(
                code=CODE_VALIDATION_FAILED,
                message=str(exc),
                status=422,
            )
        )
    return JSONResponse(_blind_session_payload(session), status_code=201)


@listening_test_router.get("/listening-tests/sessions/{session_id}")
async def get_listening_test_session(session_id: str) -> JSONResponse:
    """Return blinded session progress and trial URLs."""
    try:
        session = _get_listening_store().get_session(session_id)
    except SessionNotFoundError:
        return api_error_response(
            ApiError(
                code=CODE_LISTENING_SESSION_NOT_FOUND,
                message="Listening-test session not found.",
                status=404,
            )
        )
    except UnsupportedSchemaVersionError as exc:
        return _unsupported_schema_response(exc)
    except StimulusManifestError as exc:
        return _manifest_error_response(exc)
    return JSONResponse(_blind_session_payload(session))


@listening_test_router.get(
    "/listening-tests/sessions/{session_id}/trials/{trial_id}/audio"
)
async def get_listening_test_trial_audio(
    session_id: str,
    trial_id: str,
):
    """Serve one local stimulus by blinded session trial ID."""
    try:
        audio_path = _get_listening_store().audio_path_for_trial(session_id, trial_id)
    except SessionNotFoundError:
        return api_error_response(
            ApiError(
                code=CODE_LISTENING_SESSION_NOT_FOUND,
                message="Listening-test session not found.",
                status=404,
            )
        )
    except TrialNotFoundError:
        return api_error_response(
            ApiError(
                code=CODE_LISTENING_TRIAL_NOT_FOUND,
                message="Listening-test trial not found.",
                status=404,
            )
        )
    except UnsupportedSchemaVersionError as exc:
        return _unsupported_schema_response(exc)
    except StimulusManifestError as exc:
        return _manifest_error_response(exc)

    media_type = mimetypes.guess_type(Path(audio_path).name)[0] or "application/octet-stream"
    return FileResponse(audio_path, media_type=media_type)


@listening_test_router.post(
    "/listening-tests/sessions/{session_id}/trials/{trial_id}/ratings"
)
async def create_listening_test_rating(
    session_id: str,
    trial_id: str,
    payload: ListeningRatingCreate,
) -> JSONResponse:
    """Accept one rating, rejecting failed attention checks."""
    try:
        record = _get_listening_store().record_rating(
            session_id=session_id,
            trial_id=trial_id,
            perceived_gender=payload.perceived_gender,  # type: ignore[arg-type]
            confidence=payload.confidence,
            reaction_time_ms=payload.reaction_time_ms,
        )
        session = _get_listening_store().get_session(session_id)
    except SessionNotFoundError:
        return api_error_response(
            ApiError(
                code=CODE_LISTENING_SESSION_NOT_FOUND,
                message="Listening-test session not found.",
                status=404,
            )
        )
    except TrialNotFoundError:
        return api_error_response(
            ApiError(
                code=CODE_LISTENING_TRIAL_NOT_FOUND,
                message="Listening-test trial not found.",
                status=404,
            )
        )
    except AttentionCheckFailedError as exc:
        return api_error_response(
            ApiError(
                code=CODE_LISTENING_ATTENTION_CHECK_FAILED,
                message=str(exc),
                status=422,
            )
        )
    except DuplicateRatingError:
        return api_error_response(
            ApiError(
                code=CODE_LISTENING_RATING_EXISTS,
                message="This listening-test trial already has an accepted rating.",
                status=409,
            )
        )
    except UnsupportedSchemaVersionError as exc:
        return _unsupported_schema_response(exc)
    except StimulusManifestError as exc:
        return _manifest_error_response(exc)
    except ValueError as exc:
        return api_error_response(
            ApiError(
                code=CODE_VALIDATION_FAILED,
                message=str(exc),
                status=422,
            )
        )

    return JSONResponse(
        {
            "schema_version": SCHEMA_VERSION,
            "rating_id": record.id,
            "trial_id": record.trial_id,
            "trial_kind": "calibration" if record.trial_kind == "calibration" else "trial",
            "collection_mode": record.collection_mode,
            "accepted": True,
            "session": _blind_session_payload(session),
        },
        status_code=201,
    )
