"""Short display labels for the metrics, for compact surfaces such as the Studio cells."""

from typing import Final

from vocal_analyzer.summaries.evidence_tiers import EVIDENCE_TIERS

# Short display labels for compact surfaces (the Studio patch-bay cells render
# these uppercase). The full ``label`` stays canonical for reports and
# tooltips; keys absent here fall back to it. Keep entries terse enough that
# a bay cell never truncates ("Resonance Proxy (Formant D…" was the bug).
SHORT_LABELS: Final[dict[str, str]] = {
    "f0": "Median F0",
    "f0_tilt_coherence": "F0 / tilt coherence",
    "pitch_expressiveness": "Expressiveness",
    "f0_distribution": "Distribution",
    "pitch_range": "Pitch range",
    "pitch_dynamism_quotient": "Relative pitch variation",
    "percentage_voiced": "% Voiced",
    "formant_dispersion": "Formant dispersion",
    "resonance_scale": "Resonance scale",
    "vtl_cm": "Apparent tract length",
    "f1_median": "F1 median",
    "f2_median": "F2 median",
    "f3_median": "F3 median",
    "f4_median": "F4 median",
    "formant_ceiling_hz": "Formant search limit",
    "per_vowel_coverage": "Per-vowel coverage",
    "hnr_db": "HNR, clarity",
    "cpps_db": "CPPS",
    "voice_quality": "Voice quality H1*",
    "voice_quality_perception": "Voice quality, estimated",
    "jitter_local": "Jitter",
    "shimmer_local": "Shimmer",
    "alpha_ratio": "Alpha ratio",
    "hammarberg_index": "Hammarberg",
    "spectral_slope": "Spectral slope",
    "sibilant_cog": "Sibilant CoG",
    "sibilant_spread": "Sibilant spread",
    "sibilant_skewness": "Sibilant skewness",
    "sibilant_kurtosis": "Sibilant kurtosis",
    "speaker_similarity": "Speaker similarity",
    "num_voiced_frames": "Voiced frames",
    "duration_seconds": "Duration",
    "sample_rate": "Sample rate",
}


def metric_short_label(metric_key: str, fallback: str = "") -> str:
    """Return the compact display label for a registry key."""
    return SHORT_LABELS.get(metric_key, fallback or metric_key)


# Import-time guard: every short label
# must name a real display key — a typo'd key would silently fall back to the
# truncating full label, re-introducing the bug the map exists to fix.
assert set(SHORT_LABELS) <= set(EVIDENCE_TIERS), (
    "SHORT_LABELS names keys outside the display registry: "
    f"{sorted(set(SHORT_LABELS) - set(EVIDENCE_TIERS))}"
)
