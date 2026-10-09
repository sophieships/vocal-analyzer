"""Map every user-facing metric key to its spot in the docs site.

Every metric the dashboard can render (as produced by
:func:`vocal_analyzer.summaries.metric_registry.build_metric_displays`) has a
docs pointer here. The frontend joins on ``key`` to render the
"Learn more →" link on each tile. The corresponding test (
``tests/test_web/test_docs_registry.py``) asserts that every emittable metric
key is covered — adding a new metric without a docs pointer fails CI, which
is the drift-protection contract.

Values are in the shape ``<slug>[#<anchor>]``. The router resolves
``<slug>.html`` under ``src/vocal_analyzer/web/docs/en/``; ``#<anchor>`` is a
client-side fragment handled by the browser.

Warning entries (``MetricCategory.WARNING`` items with keys like
``warning_0``, ``warning_1``) are a DIFFERENT shape — they use a numeric
suffix per warning slot rather than a stable key — so the registry does
not list them and the drift test skips the ``warning_*`` prefix.
"""

from __future__ import annotations

from types import MappingProxyType
from typing import Final

_RAW: Final[dict[str, str]] = {
    # ── Pitch family ──────────────────────────────────────────────
    "f0": "pitch#median-f0",
    "f0_distribution": "pitch#f0-distribution",
    "pitch_expressiveness": "pitch#pitch-expressiveness",
    "pitch_range": "pitch#pitch-range",
    "pitch_dynamism_quotient": "pitch#pitch-dynamism-quotient-pdq",
    "percentage_voiced": "pitch#percentage-voiced",
    # ── Resonance / formants ──────────────────────────────────────
    "formant_dispersion": "formants#formant-dispersion",
    "vtl_cm": "formants#vocal-tract-length",
    "f1_median": "formants#f1-f2-f3-medians",
    "f2_median": "formants#f1-f2-f3-medians",
    "f3_median": "formants#f1-f2-f3-medians",
    "f4_median": "formants#f1-f2-f3-medians",
    "formant_ceiling_hz": "formants#formant-ceiling",
    "num_voiced_frames": "formants#algorithm",
    "per_vowel_coverage": "formants#per-vowel-coverage",
    # ── Voice quality ─────────────────────────────────────────────
    "voice_quality": "voice-quality#the-preferred-metric-ladder",
    "residual_h1_db": "voice-quality#the-preferred-metric-ladder",
    "cpps_db": "voice-quality#cpps",
    "alpha_ratio": "voice-quality#ltas-complements",
    "hammarberg_index": "voice-quality#ltas-complements",
    "spectral_slope": "voice-quality#ltas-complements",
    "jitter_local": "voice-quality#perturbation-measures",
    "shimmer_local": "voice-quality#perturbation-measures",
    "voice_quality_perception": "voice-quality#pvqd-perception",
    # ── HNR ───────────────────────────────────────────────────────
    "hnr_db": "hnr",
    # ── Sibilants ─────────────────────────────────────────────────
    "sibilant_cog": "sibilants#center-of-gravity",
    "sibilant_spread": "sibilants#spread",
    "sibilant_skewness": "sibilants#skewness",
    "sibilant_kurtosis": "sibilants#kurtosis",
    # ── Coherence ─────────────────────────────────────────────────
    "f0_tilt_coherence": "coherence",
    # ── Speaker similarity ────────────────────────────────────────
    "speaker_similarity": "speaker-similarity",
    # ── Recording meta ────────────────────────────────────────────
    "duration_seconds": "dashboard#metric-patch-bays",
    "sample_rate": "dashboard#metric-patch-bays",
}


METRIC_DOCS: Final[MappingProxyType[str, str]] = MappingProxyType(_RAW)


def docs_href(metric_key: str) -> str | None:
    """Return the absolute ``/docs/...`` URL for a metric key, or ``None``.

    Returning ``None`` for unknown keys lets the frontend simply omit the
    "Learn more →" link — missing pointers never raise.
    """
    ref = METRIC_DOCS.get(metric_key)
    if ref is None:
        return None
    return f"/docs/{ref}"
