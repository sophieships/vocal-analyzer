"""Speaker reference enrollment: embed a recording and store it as a named reference.

The CLI ``enroll-reference`` command and ``POST /api/v1/references`` both call
:func:`enroll_from_audio`.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

# engine.neural and its cache/manifest submodules are import-light (no
# parselmouth), so they stay at module scope. The parselmouth-backed
# engine.audio and engine.neural.speaker_embedding imports are deferred into the
# function that uses them so importing this module (and cli.app) stays light.
from vocal_analyzer.engine import neural
from vocal_analyzer.engine.install_hints import (
    SPEAKER_SIMILARITY_INSTALL_HINT,
    WESPEAKER_MODEL_HINT,
)
from vocal_analyzer.engine.neural.cache import resolve_model_path
from vocal_analyzer.engine.neural.manifest import WESPEAKER_PREPROCESSING_ID
from vocal_analyzer.storage.enrollments import Enrollment, load_enrollment, save_enrollment


class NeuralUnavailableError(RuntimeError):
    """Speaker enrollment needs the optional neural runtime."""


class EnrollmentModelMissingError(FileNotFoundError):
    """The configured speaker-embedding model file is absent."""


def _compute_source_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def enroll_from_audio(
    audio_file: Path,
    *,
    name: str,
    model_path: Path | None = None,
) -> Enrollment:
    """Compute and persist a speaker reference enrollment from an audio file."""
    # Deferred so importing this module (and cli.app) stays free of parselmouth.
    from vocal_analyzer.engine.audio import load_audio
    from vocal_analyzer.engine.neural.speaker_embedding import (
        WESPEAKER_VOXCELEB_RESNET34_MANIFEST,
        compute_speaker_embedding,
    )

    manifest = WESPEAKER_VOXCELEB_RESNET34_MANIFEST
    resolved_model_path = model_path or resolve_model_path(
        manifest.name,
        manifest.version,
        manifest.filename,
    )

    if not neural.is_available():
        raise NeuralUnavailableError(
            f"onnxruntime is not installed. {SPEAKER_SIMILARITY_INSTALL_HINT}"
        )
    if not resolved_model_path.exists():
        raise EnrollmentModelMissingError(
            f"Model file not found at {resolved_model_path}. {WESPEAKER_MODEL_HINT}"
        )

    sound = load_audio(audio_file)
    embedding, model_name, model_version = compute_speaker_embedding(
        sound,
        manifest,
        resolved_model_path,
    )
    save_enrollment(
        name=name,
        embedding=tuple(float(v) for v in embedding),
        embedding_model_name=model_name,
        embedding_model_version=model_version,
        artifact_sha256=manifest.sha256,
        preprocessing_id=WESPEAKER_PREPROCESSING_ID,
        source_path=str(audio_file.resolve()),
        source_sha256=_compute_source_sha256(audio_file),
    )
    return load_enrollment(name)
