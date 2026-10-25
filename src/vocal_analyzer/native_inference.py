"""Native model loading and enrollment access for acoustic analysis."""

from __future__ import annotations

import logging
from pathlib import Path

import numpy as np
import parselmouth

from vocal_analyzer.engine import neural
from vocal_analyzer.engine.analyzer import (
    AnalysisConfig,
    SpeakerEmbeddingData,
    analyze_workspace,
    prepare_analysis_workspace,
)
from vocal_analyzer.engine.audio import load_audio
from vocal_analyzer.engine.constants import LOW_SAMPLE_RATE_SKIP_HZ
from vocal_analyzer.engine.neural.cache import resolve_model_path
from vocal_analyzer.engine.neural.manifest import (
    WESPEAKER_EMBEDDING_IDENTITY,
    ModelIntegrityError,
)
from vocal_analyzer.engine.neural.speaker_embedding import (
    WESPEAKER_VOXCELEB_RESNET34_MANIFEST,
    AudioTooShortError,
    EmbeddingUnusableError,
    InferenceFailedError,
    compute_speaker_embedding,
)
from vocal_analyzer.engine.neural.speaker_similarity import (
    SpeakerOutcome,
    SpeakerReference,
    resolve_speaker_similarity,
)
from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.models.transcription import TranscriptSegment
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


def try_compute_speaker_similarity(
    sound: parselmouth.Sound,
    sample_rate_hz: int,
    config: AnalysisConfig,
    speaker_embedding: SpeakerEmbeddingData | None = None,
) -> SpeakerOutcome:
    """Compare against the configured enrollment through the shared gate chain.

    The embedding is computed only after the enrollment loads, unless the
    caller already has one.
    """
    model_path: Path | None = None

    def embedding_unavailable() -> str | None:
        nonlocal model_path
        model_path, reason = _speaker_embedding_prerequisite(sample_rate_hz)
        return reason

    def compute_embedding() -> tuple[SpeakerEmbeddingData | None, str | None]:
        if speaker_embedding is not None:
            return speaker_embedding, None
        assert model_path is not None
        return _compute_available_speaker_embedding(sound, model_path)

    return resolve_speaker_similarity(
        method=config.speaker_similarity_method,
        reference_name=config.speaker_reference_name,
        sample_rate_hz=sample_rate_hz,
        embedding_unavailable=embedding_unavailable,
        load_reference=_load_reference,
        compute_embedding=compute_embedding,
    )


def _load_reference(name: str) -> tuple[SpeakerReference | None, str | None]:
    try:
        enrollment = load_enrollment(name)
    except EnrollmentNotFoundError:
        return None, "enrollment_not_found"
    except (ValueError, KeyError, TypeError, OSError):
        logger.exception("Failed to load enrollment %r", name)
        return None, "enrollment_malformed"
    if enrollment.identity != WESPEAKER_EMBEDDING_IDENTITY:
        return None, "embedding_model_mismatch"
    return SpeakerReference(
        enrollment.name,
        (
            np.asarray(enrollment.embedding, dtype=np.float32),
            enrollment.embedding_model_name,
            enrollment.embedding_model_version,
        ),
    ), None


def analyze_file(
    path: Path,
    config: AnalysisConfig | None = None,
    transcript_segments: list[TranscriptSegment] | None = None,
) -> AnalysisResult:
    """Analyze an audio file, with speaker similarity against the configured enrollment.

    The speaker embedding runs on the same preprocessed sound the acoustic
    measures use, then the engine builds the result with that outcome.
    """
    config = config or AnalysisConfig()
    workspace = prepare_analysis_workspace(load_audio(path), config=config, file_path=str(path))
    outcome = try_compute_speaker_similarity(
        workspace.sound, workspace.audio_info.sample_rate, config
    )
    return analyze_workspace(
        workspace,
        config=config,
        transcript_segments=transcript_segments,
        speaker_similarity_outcome=outcome,
    )
