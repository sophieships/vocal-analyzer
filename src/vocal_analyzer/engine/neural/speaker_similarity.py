"""Cosine similarity between two speaker embeddings.

The two embeddings are typically already L2-normalized by
``compute_speaker_embedding`` (and by the enrollment storage layer),
so this helper works equally well on unit vectors. The division by
the product of norms makes it safe to call on non-normalized
vectors too.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Final, NamedTuple, NoReturn, TypeAlias

import numpy as np

from vocal_analyzer.engine.constants import LOW_SAMPLE_RATE_SKIP_HZ
from vocal_analyzer.engine.neural.manifest import WESPEAKER_VOXCELEB_RESNET34_MANIFEST
from vocal_analyzer.models.results import SpeakerSimilarityResult

logger = logging.getLogger(__name__)

_DISPLAY_DECIMALS: Final[int] = 6

Embedding: TypeAlias = tuple[np.ndarray, str, str]
SpeakerOutcome: TypeAlias = tuple[SpeakerSimilarityResult | None, str | None]


class SpeakerReference(NamedTuple):
    """An enrolled reference voice: its stored name and embedding."""

    name: str
    embedding: Embedding


def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    """Return the cosine similarity of ``a`` and ``b`` clamped to ``[-1, 1]``.

    Args:
        a: First vector. Must be 1-D and finite.
        b: Second vector. Must match ``a``'s shape and be finite.

    Returns:
        A scalar in ``[-1, 1]``, rounded to six decimals so the stored
        value renders identically across runs.

    Raises:
        ValueError: shape mismatch, non-finite entries, non-1-D input,
            or either vector has zero L2 norm.
    """
    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    if a.ndim != 1 or b.ndim != 1:
        raise ValueError(
            f"cosine_similarity requires 1-D vectors, got shapes {a.shape} and {b.shape}"
        )
    if a.shape != b.shape:
        raise ValueError(f"cosine_similarity requires matching shapes, got {a.shape} and {b.shape}")
    if not np.all(np.isfinite(a)) or not np.all(np.isfinite(b)):
        raise ValueError("cosine_similarity inputs must be finite")
    norm_a = float(np.linalg.norm(a))
    norm_b = float(np.linalg.norm(b))
    if norm_a <= 0.0 or norm_b <= 0.0:
        raise ValueError("cosine_similarity requires non-zero vectors")

    score = float(np.dot(a, b) / (norm_a * norm_b))
    # Numeric drift can push a dot product of two nearly-identical unit
    # vectors fractionally above 1.0; clamp before rounding so the
    # output is strictly within [-1, 1] for downstream validation.
    score = max(-1.0, min(1.0, score))
    return round(score, _DISPLAY_DECIMALS)


def compare_speaker_embeddings(
    current: Embedding,
    reference: Embedding,
    *,
    reference_name: str,
) -> tuple[SpeakerSimilarityResult | None, str | None]:
    """Compare supplied embeddings through the shared model and validity gates."""
    embedding, model_name, model_version = current
    reference_vector, reference_model_name, reference_model_version = reference
    manifest = WESPEAKER_VOXCELEB_RESNET34_MANIFEST
    if (model_name, model_version) != (manifest.name, manifest.version) or (
        reference_model_name,
        reference_model_version,
    ) != (model_name, model_version):
        return None, "embedding_model_mismatch"
    try:
        score = cosine_similarity(reference_vector, embedding)
    except ValueError:
        # A hand-edited enrollment, or a model whose output size changed under
        # the same name and version, reaches here with mismatched vectors.
        logger.exception(
            "cosine_similarity failed for reference %r (enrolled dim=%d, live dim=%d)",
            reference_name,
            np.size(reference_vector),
            np.size(embedding),
        )
        return None, "embedding_unusable"
    return SpeakerSimilarityResult(
        cosine_similarity=score,
        reference_name=reference_name,
        embedding_model_name=model_name,
        embedding_model_version=model_version,
        reference_model_name=reference_model_name,
        reference_model_version=reference_model_version,
    ), None


def resolve_speaker_similarity(
    *,
    method: str,
    reference_name: str | None,
    sample_rate_hz: int,
    embedding_unavailable: Callable[[], str | None],
    load_reference: Callable[[str], tuple[SpeakerReference | None, str | None]],
    compute_embedding: Callable[[], tuple[Embedding | None, str | None]],
) -> SpeakerOutcome:
    """Run the speaker-similarity gates in order and compare when all pass.

    The gates, in order: the method is ``cosine``; a reference is named; the
    recording is at least 16 kHz; the adapter can produce an embedding
    (``embedding_unavailable`` returns its reason otherwise); the reference
    loads and was made by the current model; the embedding is computed; the
    two vectors compare. Each failed gate returns ``(None, reason)``. The
    native and browser adapters supply the three callables.
    """
    if method != "cosine":
        return None, "speaker_similarity_disabled"
    if reference_name is None:
        return None, "no_reference"
    if sample_rate_hz < LOW_SAMPLE_RATE_SKIP_HZ:
        return None, "sample_rate_below_16khz"
    reason = embedding_unavailable()
    if reason is not None:
        return None, reason
    reference, reason = load_reference(reference_name)
    if reference is None:
        return None, reason
    manifest = WESPEAKER_VOXCELEB_RESNET34_MANIFEST
    if reference.embedding[1:] != (manifest.name, manifest.version):
        return None, "embedding_model_mismatch"
    current, reason = compute_embedding()
    if current is None:
        return None, reason
    return compare_speaker_embeddings(current, reference.embedding, reference_name=reference.name)


def _after_embedding_gate(*_args: object) -> NoReturn:
    raise AssertionError("the native_inference_not_loaded gate returns first")


def resolve_without_native_inference(
    method: str, reference_name: str | None, sample_rate_hz: int
) -> SpeakerOutcome:
    """Return the outcome an engine call records when no native adapter ran.

    Enrollments and the speaker model load in ``vocal_analyzer.native_inference``,
    above the engine, so the gates stop at ``native_inference_not_loaded``.
    """
    return resolve_speaker_similarity(
        method=method,
        reference_name=reference_name,
        sample_rate_hz=sample_rate_hz,
        embedding_unavailable=lambda: "native_inference_not_loaded",
        load_reference=_after_embedding_gate,
        compute_embedding=_after_embedding_gate,
    )


__all__ = [
    "Embedding",
    "SpeakerOutcome",
    "SpeakerReference",
    "compare_speaker_embeddings",
    "cosine_similarity",
    "resolve_speaker_similarity",
    "resolve_without_native_inference",
]
