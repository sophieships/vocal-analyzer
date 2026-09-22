"""Cosine similarity between two speaker embeddings.

The two embeddings are typically already L2-normalised by
``compute_speaker_embedding`` (and by the enrollment storage layer),
so this helper works equally well on unit vectors. The division by
the product of norms makes it safe to call on non-normalised
vectors too.
"""

from __future__ import annotations

from typing import Final

import numpy as np

from vocal_analyzer.engine.neural.manifest import WESPEAKER_VOXCELEB_RESNET34_MANIFEST
from vocal_analyzer.models.results import SpeakerSimilarityResult

_DISPLAY_DECIMALS: Final[int] = 6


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


__all__ = ["cosine_similarity"]


def compare_speaker_embeddings(
    current: tuple[np.ndarray, str, str],
    reference: tuple[np.ndarray, str, str],
    *,
    reference_name: str,
) -> tuple[SpeakerSimilarityResult | None, str | None]:
    """Compare supplied embeddings through the shared model and validity gates."""
    embedding, model_name, model_version = current
    reference_vector, reference_model_name, reference_model_version = reference
    manifest = WESPEAKER_VOXCELEB_RESNET34_MANIFEST
    if (model_name, model_version) != (manifest.name, manifest.version) or (
        reference_model_name, reference_model_version
    ) != (model_name, model_version):
        return None, "embedding_model_mismatch"
    try:
        score = cosine_similarity(reference_vector, embedding)
    except ValueError:
        return None, "embedding_unusable"
    return SpeakerSimilarityResult(
        cosine_similarity=score,
        reference_name=reference_name,
        embedding_model_name=model_name,
        embedding_model_version=model_version,
        reference_model_name=reference_model_name,
        reference_model_version=reference_model_version,
    ), None
