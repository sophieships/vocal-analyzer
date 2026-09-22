"""Native model loading and enrollment access for acoustic analysis."""

from __future__ import annotations

import logging
from pathlib import Path

import numpy as np
import parselmouth

from vocal_analyzer.engine import neural
from vocal_analyzer.engine.analyzer import AnalysisConfig, SpeakerEmbeddingData
from vocal_analyzer.engine.constants import LOW_SAMPLE_RATE_SKIP_HZ
from vocal_analyzer.engine.neural.cache import resolve_model_path
from vocal_analyzer.engine.neural.manifest import ModelIntegrityError
from vocal_analyzer.engine.neural.speaker_embedding import (
    WESPEAKER_VOXCELEB_RESNET34_MANIFEST,
    AudioTooShortError,
    EmbeddingUnusableError,
    InferenceFailedError,
    compute_speaker_embedding,
)
from vocal_analyzer.engine.neural.speaker_similarity import compare_speaker_embeddings
from vocal_analyzer.models.results import SpeakerSimilarityResult
from vocal_analyzer.storage.enrollments import EnrollmentNotFoundError, load_enrollment

logger = logging.getLogger(__name__)


def _speaker_embedding_prerequisite(
    sample_rate_hz: int,
) -> tuple[Path | None, str | None]:
    """Resolve the optional runtime/model gate without running inference."""
    if sample_rate_hz < LOW_SAMPLE_RATE_SKIP_HZ:
        return None, "sample_rate_below_16khz"
    if not neural.is_available():
        return None, "onnxruntime_not_available"
    manifest = WESPEAKER_VOXCELEB_RESNET34_MANIFEST
    model_path = resolve_model_path(manifest.name, manifest.version, manifest.filename)
    if not model_path.exists():
        return None, "model_not_downloaded"
    return model_path, None


def _compute_available_speaker_embedding(
    sound: parselmouth.Sound,
    model_path: Path,
) -> tuple[SpeakerEmbeddingData | None, str | None]:
    """Run inference after the runtime/model-file prerequisite has passed."""
    manifest = WESPEAKER_VOXCELEB_RESNET34_MANIFEST
    try:
        embedding, model_name, model_version = compute_speaker_embedding(
            sound,
            manifest,
            model_path,
        )
    except neural.OnnxRuntimeNotAvailableError:
        return None, "onnxruntime_not_available"
    except ModelIntegrityError:
        return None, "model_integrity_mismatch"
    except FileNotFoundError:
        return None, "model_not_downloaded"
    except AudioTooShortError:
        return None, "audio_too_short"
    except EmbeddingUnusableError:
        return None, "embedding_unusable"
    except InferenceFailedError:
        logger.exception("Speaker-embedding inference failed")
        return None, "inference_failed"
    return (embedding, model_name, model_version), None


def try_compute_speaker_embedding(
    sound: parselmouth.Sound,
    sample_rate_hz: int,
) -> tuple[SpeakerEmbeddingData | None, str | None]:
    """Best-effort WeSpeaker embedding for storage or later comparison.

    Returns a process-local embedding tuple on success and one stable reason
    code on every expected optional-tier failure. Callers may therefore add
    this capability without making ordinary acoustic analysis depend on the
    neural extra or downloaded model.
    """
    model_path, reason = _speaker_embedding_prerequisite(sample_rate_hz)
    if reason is not None or model_path is None:
        return None, reason
    return _compute_available_speaker_embedding(sound, model_path)


def _try_compute_speaker_similarity(
    sound: parselmouth.Sound,
    sample_rate_hz: int,
    config: AnalysisConfig,
    speaker_embedding: SpeakerEmbeddingData | None = None,
) -> tuple[SpeakerSimilarityResult | None, str | None]:
    """Resolve native prerequisites and compare through the shared embedding gates."""
    if config.speaker_similarity_method != "cosine":
        return None, "speaker_similarity_disabled"
    if config.speaker_reference_name is None:
        return None, "no_reference"
    manifest = WESPEAKER_VOXCELEB_RESNET34_MANIFEST
    model_path, reason = _speaker_embedding_prerequisite(sample_rate_hz)
    if reason is not None or model_path is None:
        return None, reason

    try:
        enrollment = load_enrollment(config.speaker_reference_name)
    except EnrollmentNotFoundError:
        return None, "enrollment_not_found"
    except (ValueError, KeyError, TypeError, OSError):
        logger.exception(
            "Failed to load enrollment %r",
            config.speaker_reference_name,
        )
        return None, "enrollment_malformed"

    if (
        enrollment.embedding_model_name != manifest.name
        or enrollment.embedding_model_version != manifest.version
    ):
        return None, "embedding_model_mismatch"

    computed = speaker_embedding
    if computed is None:
        computed, reason = _compute_available_speaker_embedding(sound, model_path)
        if reason is not None or computed is None:
            return None, reason
    return compare_speaker_embeddings(
        computed,
        (
            np.asarray(enrollment.embedding, dtype=np.float32),
            enrollment.embedding_model_name,
            enrollment.embedding_model_version,
        ),
        reference_name=enrollment.name,
    )
