"""Display formatting and withholding-reason helpers for saved metrics."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Final

from vocal_analyzer.models.results import AnalysisResult, MetricEvidence

REASON_DISPLAY: Final[dict[str, str]] = {
    "low_snr": "low SNR",
    "low_effective_bandwidth": "effective bandwidth at or below 4 kHz",
    "high_f0_burg_instability": "high F0 above 200 Hz",
    "source_filter_coupling": "F0 close to F1",
    "sample_rate_below_16khz": "sample rate below 16 kHz",
    "insufficient_usable_formants": "fewer than 3 usable formants",
    "high_f0_suppression": "high F0 above the suppression threshold",
    "correction_failed": "H1-H2 correction fell back",
    "voice_quality_extraction_failed": "voice-quality extraction failed",
    "harmonics_invalid_pitch": "no usable median pitch for H1-H2",
    "harmonics_above_nyquist": "pitch too high for H1-H2 at this sample rate",
    "model_not_installed": "speaker model not installed",
    "incompatible_model": "model trained on other measurement methods",
    "too_few_voiced_frames": "under 3 seconds of usable voiced speech",
    "scale_out_of_range": "outside the estimator's shift range",
    "too_little_sound_variety": "not enough speech variety (e.g. a sustained vowel)",
    "competing_scale_minimum": "ambiguous spectral match",
}

SHOWN_RESONANCE_SCALE_REASONS: Final = frozenset(
    {
        "sample_rate_below_16khz",
        "too_few_voiced_frames",
        "scale_out_of_range",
        "too_little_sound_variety",
        "competing_scale_minimum",
    }
)


def render_reasons(reasons: Sequence[str]) -> str:
    """Render reason token codes as a comma-separated display string."""
    return ", ".join(REASON_DISPLAY.get(reason, reason.replace("_", " ")) for reason in reasons)


def format_resonance_scale_value(scale: float) -> str:
    """Format a dimensionless ``resonance_scale`` ratio alongside its percent delta."""
    pct = (scale - 1.0) * 100.0
    sign = "+" if pct >= 0.05 else ""
    return f"{scale:.2f}\u00d7 ({sign}{pct:.1f}%)"


def build_resonance_scale_entry(
    result: AnalysisResult,
    *,
    evidence_extras: Callable[[MetricEvidence | None], dict[str, object]],
) -> tuple[float | None, str, dict[str, object]] | None:
    """Return ``(value, formatted_value, extras)`` for ``resonance_scale``, or ``None``."""
    evidence = result.metric_evidence.get("resonance_scale")
    rs = result.resonance_scale
    if rs is not None:
        extras: dict[str, object] = {
            "interval_low": rs.interval_low,
            "interval_high": rs.interval_high,
            "voiced_s": rs.voiced_s,
            "fit_rms_db": rs.fit_rms_db,
            "template_variety": rs.template_variety,
            **evidence_extras(evidence),
        }
        return (rs.scale, format_resonance_scale_value(rs.scale), extras)
    if evidence is not None and SHOWN_RESONANCE_SCALE_REASONS.intersection(evidence.reasons):
        return (
            None,
            "",
            {
                **evidence_extras(evidence),
                "unavailable_note": render_reasons(evidence.reasons),
            },
        )
    return None
