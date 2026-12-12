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
    "f0_distribution": "pitch#distribution",
    "pitch_expressiveness": "pitch#expressiveness",
    "pitch_range": "pitch#pitch-range",
    "pitch_dynamism_quotient": "pitch#relative-pitch-variation",
    "percentage_voiced": "pitch#voiced",
    # ── Resonance / formants ──────────────────────────────────────
    "formant_dispersion": "resonance#formant-dispersion",
    "vtl_cm": "resonance#apparent-tract-length",
    "f1_median": "resonance#formant-medians",
    "f2_median": "resonance#formant-medians",
    "f3_median": "resonance#formant-medians",
    "f4_median": "resonance#formant-medians",
    "formant_ceiling_hz": "resonance#formant-search-limit",
    "num_voiced_frames": "pitch#voiced",
    "per_vowel_coverage": "resonance#per-vowel-coverage",
    "resonance_f1_f3": "resonance#resonance-f1f3",
    "resonance_scale": "resonance#resonance-scale",
    # ── Voice quality ─────────────────────────────────────────────
    "voice_quality": "quality#voice-quality-h1",
    "cpps_db": "quality#cpps",
    "alpha_ratio": "spectral#alpha-ratio",
    "hammarberg_index": "spectral#hammarberg",
    "spectral_slope": "spectral#spectral-slope",
    "jitter_local": "quality#jitter-shimmer",
    "shimmer_local": "quality#jitter-shimmer",
    "voice_quality_perception": "quality#voice-quality-estimated",
    # ── HNR ───────────────────────────────────────────────────────
    "hnr_db": "quality#hnr-clarity",
    # ── Sibilants ─────────────────────────────────────────────────
    "sibilant_cog": "spectral#sibilant-cog",
    "sibilant_spread": "spectral#sibilant-spread",
    "sibilant_skewness": "spectral#sibilant-skewness",
    "sibilant_kurtosis": "spectral#sibilant-kurtosis",
    # ── Coherence ─────────────────────────────────────────────────
    "f0_tilt_coherence": "pitch#f0-tilt-coherence",
    # ── Speaker similarity ────────────────────────────────────────
    "speaker_similarity": "speaker-similarity",
    # ── Recording meta ────────────────────────────────────────────
    "duration_seconds": "recording#accepted-files",
    "sample_rate": "recording#accepted-files",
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
