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
            f"cosine_similarity requires 1-D vectors, got shapes {a.shape} and "
            f"{b.shape}"
        )
    if a.shape != b.shape:
        raise ValueError(
            f"cosine_similarity requires matching shapes, got {a.shape} and "
            f"{b.shape}"
        )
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
