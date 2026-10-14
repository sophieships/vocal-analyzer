"""User-enrolled speaker-embedding references.

An enrollment is a single JSON blob on the local filesystem pairing a
user-chosen name with a pre-computed speaker embedding plus the
model identifiers it was computed under. The analyzer reads these
records (via ``load_enrollment``) to drive the optional speaker
similarity metric. Enrollment is a deliberate action exposed by the
CLI, dashboard, and local API.

The v1 storage layout intentionally treats enrollments as flat named
blobs (no profile binding, no metadata beyond the embedding and a
creation timestamp). Profile-aware references are a future concern.

No default references ship with the project, per issue #104. A
reference is always user-recorded, so the analyzer surfaces cosine
similarity as a *descriptive tracking cue* — not a judgement of the
voice against any population baseline.

Enrollments record the model artifact sha256 and preprocessing identity.
Files written before those fields existed load as legacy records whose
identity never matches a current one, so comparing against them fails with
``embedding_model_mismatch`` until the reference is enrolled again.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from math import isfinite
from pathlib import Path
from typing import Final

from vocal_analyzer.engine.neural.manifest import SpeakerEmbeddingIdentity
from vocal_analyzer.models.speaker import sanitize_name
from vocal_analyzer.storage.atomic import atomic_write_text
from vocal_analyzer.storage.paths import DEFAULT_DATA_ROOT

logger = logging.getLogger(__name__)

_ENROLLMENT_SUBDIR: Final[str] = "enrollments"


class EnrollmentNotFoundError(KeyError):
    """Raised when ``load_enrollment`` is asked for a non-existent name."""


@dataclass(frozen=True)
class Enrollment:
    """A single enrolled speaker reference."""

    name: str
    embedding: tuple[float, ...]
    embedding_model_name: str
    embedding_model_version: str
    source_path: str
    source_sha256: str
    created_at: str
    artifact_sha256: str | None = None
    preprocessing_id: str | None = None

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError("enrollment.name must be non-empty")
        if not self.embedding:
            raise ValueError("enrollment.embedding must be non-empty")
        if not all(isinstance(v, (int, float)) and isfinite(float(v)) for v in self.embedding):
            raise ValueError("enrollment.embedding must contain finite floats only")
        for field_name in (
            "embedding_model_name",
            "embedding_model_version",
            "source_path",
            "source_sha256",
            "created_at",
        ):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value:
                raise ValueError(f"enrollment.{field_name} must be a non-empty string")
        if (self.artifact_sha256 is None) != (self.preprocessing_id is None):
            raise ValueError("enrollment identity fields must be set together")
        if self.artifact_sha256 == "" or self.preprocessing_id == "":
            raise ValueError("enrollment identity fields must be non-empty")

    @property
    def identity(self) -> SpeakerEmbeddingIdentity:
        return SpeakerEmbeddingIdentity(
            self.embedding_model_name,
            self.embedding_model_version,
            self.artifact_sha256,
            self.preprocessing_id,
        )

    def to_dict(self) -> dict:
        data: dict[str, object] = {
            "name": self.name,
            "embedding": list(self.embedding),
            "embedding_model_name": self.embedding_model_name,
            "embedding_model_version": self.embedding_model_version,
            "source_path": self.source_path,
            "source_sha256": self.source_sha256,
            "created_at": self.created_at,
        }
        if self.artifact_sha256 is not None:
            data["artifact_sha256"] = self.artifact_sha256
            data["preprocessing_id"] = self.preprocessing_id
        return data

    @classmethod
    def from_dict(cls, data: dict) -> Enrollment:
        raw_embedding = data["embedding"]
        if not isinstance(raw_embedding, list) or not raw_embedding:
            raise ValueError("enrollment.embedding must be a non-empty list")
        embedding = tuple(float(value) for value in raw_embedding)
        if not all(isfinite(value) for value in embedding):
            raise ValueError("enrollment.embedding must contain finite floats only")
        return cls(
            name=str(data["name"]),
            embedding=embedding,
            embedding_model_name=str(data["embedding_model_name"]),
            embedding_model_version=str(data["embedding_model_version"]),
            source_path=str(data["source_path"]),
            source_sha256=str(data["source_sha256"]),
            created_at=str(data["created_at"]),
            artifact_sha256=_optional_str(data, "artifact_sha256"),
            preprocessing_id=_optional_str(data, "preprocessing_id"),
        )


def _optional_str(data: dict, key: str) -> str | None:
    value = data.get(key)
    return None if value is None else str(value)


def enrollment_dir() -> Path:
    """Return the directory on disk where enrollment JSON files live."""
    return DEFAULT_DATA_ROOT / _ENROLLMENT_SUBDIR


def _enrollment_path(name: str, directory: Path | None = None) -> Path:
    base = directory if directory is not None else enrollment_dir()
    return base / f"{sanitize_name(name)}.json"


def save_enrollment(
    *,
    name: str,
    embedding: tuple[float, ...],
    embedding_model_name: str,
    embedding_model_version: str,
    artifact_sha256: str,
    preprocessing_id: str,
    source_path: str,
    source_sha256: str,
    directory: Path | None = None,
    created_at: str | None = None,
) -> Path:
    """Serialise an enrollment to disk via atomic rename.

    Returns the file path the enrollment was written to. Overwrites an
    existing enrollment with the same name — users re-record against
    their own references all the time and we do not want save to fail
    on iterate-and-improve workflows.
    """
    enrollment = Enrollment(
        name=sanitize_name(name),
        embedding=tuple(float(v) for v in embedding),
        embedding_model_name=embedding_model_name,
        embedding_model_version=embedding_model_version,
        source_path=source_path,
        source_sha256=source_sha256,
        created_at=created_at or datetime.now(UTC).isoformat(),
        artifact_sha256=artifact_sha256,
        preprocessing_id=preprocessing_id,
    )
    path = _enrollment_path(enrollment.name, directory=directory)
    # atomic_write_text does tmp + fsync + os.replace with tmp cleanup on
    # failure; the bare write_text + os.replace here could land the rename
    # before the data on power loss, leaving a truncated enrollment file.
    # 0600: an enrollment carries the same raw speaker embedding the session
    # sidecars keep private.
    atomic_write_text(path, json.dumps(enrollment.to_dict(), indent=2), file_mode=0o600)
    return path


def load_enrollment(
    name: str,
    *,
    directory: Path | None = None,
) -> Enrollment:
    """Read an enrollment by name, raising if it does not exist."""
    path = _enrollment_path(name, directory=directory)
    if not path.exists():
        raise EnrollmentNotFoundError(f"no enrollment named {name!r} at {path}")
    data = json.loads(path.read_text())
    return Enrollment.from_dict(data)


def delete_enrollment(
    name: str,
    *,
    directory: Path | None = None,
) -> bool:
    """Delete an enrollment by name, returning whether a file was removed."""
    path = _enrollment_path(name, directory=directory)
    if not path.exists():
        return False
    path.unlink()
    return True


def list_enrollments(directory: Path | None = None) -> list[Enrollment]:
    """Return all enrollments sorted most-recently-created first.

    Malformed files are logged and skipped rather than raising, so a
    single corrupt record does not hide the rest of the user's
    enrollments from the listing command.
    """
    base = directory if directory is not None else enrollment_dir()
    if not base.exists():
        return []
    enrollments: list[Enrollment] = []
    for path in sorted(base.glob("*.json")):
        try:
            data = json.loads(path.read_text())
            enrollments.append(Enrollment.from_dict(data))
        except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
            logger.warning(
                "Skipping malformed enrollment file %s",
                path,
                exc_info=True,
            )
    enrollments.sort(key=lambda e: (e.created_at, e.name), reverse=True)
    return enrollments


__all__ = [
    "Enrollment",
    "EnrollmentNotFoundError",
    "enrollment_dir",
    "list_enrollments",
    "load_enrollment",
    "save_enrollment",
]
