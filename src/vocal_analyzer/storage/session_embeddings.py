"""Private per-session WeSpeaker embedding sidecars.

Raw speaker embeddings are sensitive and are not part of the public analysis
or session JSON. The web worker stores one validated sidecar inside the owning
job directory; deleting the job therefore removes the embedding automatically.

Schema version 2 records the model artifact sha256 and preprocessing identity.
Version 1 sidecars still load, as legacy records whose identity can never match
a current one (docs/neural/wespeaker.md, "Cohorts and upgrades").
"""

from __future__ import annotations

import contextlib
import json
import stat
from dataclasses import dataclass
from math import isfinite
from pathlib import Path
from typing import Final

from vocal_analyzer.engine.neural.manifest import SpeakerEmbeddingIdentity
from vocal_analyzer.storage.atomic import atomic_write_text

SESSION_EMBEDDING_FILENAME: Final[str] = "speaker-embedding.json"
SESSION_EMBEDDING_SCHEMA_VERSION: Final[int] = 2
_LEGACY_SCHEMA_VERSION: Final[int] = 1


@dataclass(frozen=True)
class SessionEmbedding:
    """A model-versioned embedding owned by one saved analysis session."""

    embedding: tuple[float, ...]
    model_name: str
    model_version: str
    artifact_sha256: str | None = None
    preprocessing_id: str | None = None

    def __post_init__(self) -> None:
        if not self.embedding:
            raise ValueError("session embedding must be non-empty")
        if not all(isfinite(float(value)) for value in self.embedding):
            raise ValueError("session embedding must contain finite floats only")
        if not sum(value * value for value in self.embedding) > 0.0:
            # Embeddings are L2-normalised at creation, so a vector with no
            # representable norm is malformed input; rejecting it here lets
            # trajectory math treat every loaded embedding as cosine-usable.
            # Sum of squares, not any(): components like 1e-300 are truthy
            # but their squares underflow to exactly the zero norm that
            # cosine_similarity rejects.
            raise ValueError("session embedding must have non-zero norm")
        if not self.model_name:
            raise ValueError("session embedding model_name must be non-empty")
        if not self.model_version:
            raise ValueError("session embedding model_version must be non-empty")
        if (self.artifact_sha256 is None) != (self.preprocessing_id is None):
            raise ValueError("session embedding identity fields must be set together")
        if self.artifact_sha256 == "" or self.preprocessing_id == "":
            raise ValueError("session embedding identity fields must be non-empty")

    @property
    def legacy(self) -> bool:
        """True for a schema-1 sidecar, which has no artifact or preprocessing identity."""
        return self.artifact_sha256 is None

    @property
    def identity(self) -> SpeakerEmbeddingIdentity:
        return SpeakerEmbeddingIdentity(
            self.model_name, self.model_version, self.artifact_sha256, self.preprocessing_id
        )

    def to_dict(self) -> dict[str, object]:
        data: dict[str, object] = {
            "schema_version": (
                _LEGACY_SCHEMA_VERSION if self.legacy else SESSION_EMBEDDING_SCHEMA_VERSION
            ),
            "embedding": list(self.embedding),
            "model_name": self.model_name,
            "model_version": self.model_version,
        }
        if not self.legacy:
            data["artifact_sha256"] = self.artifact_sha256
            data["preprocessing_id"] = self.preprocessing_id
        return data

    @classmethod
    def from_dict(cls, data: object) -> SessionEmbedding:
        if not isinstance(data, dict):
            raise ValueError("session embedding payload must be an object")
        schema_version = data.get("schema_version")
        if schema_version not in (_LEGACY_SCHEMA_VERSION, SESSION_EMBEDDING_SCHEMA_VERSION):
            raise ValueError("unsupported session embedding schema_version")
        raw = data.get("embedding")
        if not isinstance(raw, list) or not raw:
            raise ValueError("session embedding must be a non-empty list")
        legacy = schema_version == _LEGACY_SCHEMA_VERSION
        return cls(
            embedding=tuple(float(value) for value in raw),
            model_name=str(data.get("model_name") or ""),
            model_version=str(data.get("model_version") or ""),
            artifact_sha256=None if legacy else str(data.get("artifact_sha256") or ""),
            preprocessing_id=None if legacy else str(data.get("preprocessing_id") or ""),
        )


def save_session_embedding(path: Path, embedding: SessionEmbedding) -> None:
    """Atomically persist a private sidecar without recreating its owner."""
    atomic_write_text(
        path,
        json.dumps(embedding.to_dict(), indent=2, sort_keys=True),
        create_parent=False,
        file_mode=0o600,
    )


def load_session_embedding(path: Path) -> SessionEmbedding:
    """Load and validate an embedding sidecar, hardening legacy permissions.

    ``FileNotFoundError`` remains distinct so trajectory callers can count an
    ordinary legacy/missing embedding without treating it as malformed state.
    """
    data = json.loads(path.read_text())
    # Early sidecars were written with the process umask, commonly 0644.
    # Narrow them lazily as history is read — but only best-effort and only
    # after the read: a chmod failure (read-only mount, foreign-owned file)
    # must never turn a perfectly readable embedding into a hard error.
    if stat.S_IMODE(path.stat().st_mode) & 0o077:
        with contextlib.suppress(OSError):
            path.chmod(0o600)
    return SessionEmbedding.from_dict(data)


__all__ = [
    "SESSION_EMBEDDING_FILENAME",
    "SESSION_EMBEDDING_SCHEMA_VERSION",
    "SessionEmbedding",
    "load_session_embedding",
    "save_session_embedding",
]
