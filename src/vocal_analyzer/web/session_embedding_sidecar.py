"""The private session-embedding sidecar an analysis job writes beside its result."""

from __future__ import annotations

import logging
import sqlite3

from vocal_analyzer.engine.analyzer import SpeakerEmbeddingData
from vocal_analyzer.engine.neural.manifest import WESPEAKER_EMBEDDING_IDENTITY
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.storage.session_embeddings import SessionEmbedding, save_session_embedding

logger = logging.getLogger(__name__)


def save_job_session_embedding(
    store: JobStore, job_id: str, *, attempt: int, embedding: SpeakerEmbeddingData,
) -> bool:
    """Write the job's sidecar; return False when a retry has fenced this worker."""
    vector, model_name, model_version = embedding
    try:
        # The attempt check is a plain read, so a retry can fence this
        # worker in the moment before the write lands. The sidecar is
        # optional and a stale one beside a fenced row is ignored by
        # every reader.
        if not store.attempt_is_current(job_id, attempt):
            return False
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
    except (OSError, TypeError, ValueError, sqlite3.Error):
        # The optional trajectory must never turn an otherwise valid
        # acoustic analysis into an errored job.
        logger.exception("Failed to persist session embedding for job %s.", job_id)
    return True
