"""Saved-session speaker vectors: the private sidecar, its save failure and its recomputation.

A completed analysis whose vector cannot be saved stays ``done`` and records the
failure in the job's ``speaker_vector_error``; the next similarity-trajectory
read recomputes the vector from the stored audio (ADR 0007, point 5).
"""

from __future__ import annotations

import logging
import sqlite3

from vocal_analyzer.engine.analyzer import SpeakerEmbeddingData
from vocal_analyzer.engine.audio import (
    AudioLoadError,
    AudioTooShortError,
    UnusableAudioError,
    load_audio,
    preprocess_audio,
)
from vocal_analyzer.engine.neural.manifest import WESPEAKER_EMBEDDING_IDENTITY
from vocal_analyzer.native_inference import try_compute_speaker_embedding
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.storage.session_embeddings import SessionEmbedding, save_session_embedding
from vocal_analyzer.web.errors import CODE_SPEAKER_VECTOR_SAVE_FAILED

logger = logging.getLogger(__name__)


def save_failure(exc: BaseException) -> dict[str, str]:
    """The job's record of a speaker vector that could not be saved.

    The message names only the exception class: the job is readable over the
    API, so paths and driver errors stay in the log.
    """
    return {
        "code": CODE_SPEAKER_VECTOR_SAVE_FAILED,
        "message": f"The speaker vector could not be saved ({type(exc).__name__}).",
    }


def save_speaker_vector(store: JobStore, job_id: str, embedding: SpeakerEmbeddingData) -> None:
    """Write a job's private WeSpeaker sidecar."""
    vector, model_name, model_version = embedding
    save_session_embedding(
        store.session_embedding_path(job_id),
        SessionEmbedding(
            embedding=tuple(float(value) for value in vector),
            model_name=model_name,
            model_version=model_version,
            artifact_sha256=WESPEAKER_EMBEDDING_IDENTITY.artifact_sha256,
            preprocessing_id=WESPEAKER_EMBEDDING_IDENTITY.preprocessing_id,
        ),
    )


def save_job_session_embedding(
    store: JobStore,
    job_id: str,
    *,
    attempt: int,
    embedding: SpeakerEmbeddingData,
) -> bool:
    """Write the job's sidecar; return False when a retry has fenced this worker.

    A failed write leaves the analysis to complete without the vector and records
    the failure in the job's ``speaker_vector_error`` (ADR 0007, point 5).
    """
    try:
        # The attempt check is a plain read, so a retry can fence this
        # worker in the moment before the write lands. The sidecar is
        # optional and a stale one beside a fenced row is ignored by
        # every reader.
        if not store.attempt_is_current(job_id, attempt):
            return False
        save_speaker_vector(store, job_id, embedding)
    except (OSError, TypeError, ValueError, sqlite3.Error) as exc:
        logger.exception("Failed to persist session embedding for job %s.", job_id)
        store.update(job_id, expected_attempt=attempt, speaker_vector_error=save_failure(exc))
    return True


def recompute_speaker_vector(store: JobStore, job_id: str) -> bool:
    """Recompute and save the vector of a session whose save failed.

    Returns True when the sidecar was written and the job's recorded failure
    cleared. A session without a recorded failure or without its audio, or whose
    embedding is unavailable, stays as it is; a failed recomputation records its
    own error.
    """
    job = store.read_job_blob(job_id, include_result=False)
    if job is None or job.status != "done" or job.speaker_vector_error is None:
        return False
    audio = store.resolve_audio_path(job_id, job.audio_path)
    if audio is None:
        return False
    try:
        sound = load_audio(audio)
        # The analysis embeds the preprocessed sound, gated on the source rate.
        embedding, reason = try_compute_speaker_embedding(
            preprocess_audio(sound),
            int(sound.sampling_frequency),
        )
        if embedding is None:
            logger.info("Session embedding still unavailable for job %s (%s).", job_id, reason)
            return False
        save_speaker_vector(store, job_id, embedding)
    except (
        AudioLoadError,
        AudioTooShortError,
        UnusableAudioError,
        OSError,
        TypeError,
        ValueError,
    ) as exc:
        logger.warning(
            "Recomputing the session embedding for job %s failed.", job_id, exc_info=True
        )
        store.update(job_id, expected_attempt=job.attempt, speaker_vector_error=save_failure(exc))
        return False
    store.update(job_id, expected_attempt=job.attempt, speaker_vector_error=None)
    return True
