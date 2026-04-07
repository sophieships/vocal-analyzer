"""Shared voice-quality render helper used by both Rich and HTML renderers.

Both ``cli/display.py`` and ``cli/html_report.py`` need to format the same
``VoiceQualityResult`` payload — keeping a single source of truth here means a
new suppression rule (or correction-failure note) only has to be added once.
"""

from __future__ import annotations

from vocal_analyzer.engine.analyzer import LOW_SAMPLE_RATE_SKIP_HZ
from vocal_analyzer.engine.voice_quality import HIGH_F0_SUPPRESSION_HZ
from vocal_analyzer.models.results import AnalysisResult

_CORRECTION_FAILED_NOTE = (
    "Corrected H1-H2 / H1-A3 pipeline failed; showing raw H1-H2 fallback."
)
# Used when suppression already blocks any raw value from being shown, so the
# generic "showing raw H1-H2 fallback" phrasing would contradict the value
# column.
_CORRECTION_FAILED_UNDER_SUPPRESSION_NOTE = (
    "The corrected H1-H2 / H1-A3 pipeline also failed for this recording."
)


def _label_for_preferred_metric(result: AnalysisResult) -> str:
    """Return the display label for whichever metric will be shown.

    Mirrors the dispatch order used by ``VoiceQualityResult.preferred_value``:
    explicit ``preferred_metric`` first, then the legacy ordered fallback.
    """
    vq = result.voice_quality
    if vq is None:
        return "raw H1-H2"
    if vq.preferred_metric == "h1_a3":
        return "H1*-A3*"
    if vq.preferred_metric == "corrected_h1_h2":
        return "corrected H1*-H2*"
    if vq.preferred_metric == "raw_h1_h2":
        return "raw H1-H2"
    if vq.h1_a3_db is not None:
        return "H1*-A3*"
    if vq.corrected_h1_h2_db is not None:
        return "corrected H1*-H2*"
    return "raw H1-H2"


def _append_note(base: str | None, addition: str) -> str:
    """Concatenate two note fragments with a single space separator."""
    if base is None or base == "":
        return addition
    return f"{base} {addition}"


def voice_quality_render_parts(
    result: AnalysisResult,
) -> tuple[str, str, str | None]:
    """Return ``(label, value_text, optional_note)`` for one voice-quality row.

    The note slot carries renderer-friendly caveats: the high-F0 suppression
    message and/or a ``correction_failed`` fallback note when the corrected
    H1-H2 / H1-A3 pipeline crashed. Renderers display it as dimmed secondary
    text alongside the main value.
    """
    vq = result.voice_quality

    if vq is None:
        if result.spectral_tilt is not None:
            return ("Spectral tilt (H1-H2)", f"{result.spectral_tilt:.1f} dB", None)
        if result.audio_info.sample_rate < LOW_SAMPLE_RATE_SKIP_HZ:
            return (
                "Voice quality",
                "skipped — sample rate below 16 kHz",
                None,
            )
        return ("Voice quality", "unavailable", None)

    if vq.raw_h1_h2_suppressed_at_high_f0:
        raw_note = (
            f"Raw H1-H2 retained at {vq.raw_h1_h2_db:.1f} dB for compatibility."
            if vq.raw_h1_h2_db is not None
            else "Raw H1-H2 retained for compatibility."
        )
        combined_note = (
            _append_note(raw_note, _CORRECTION_FAILED_UNDER_SUPPRESSION_NOTE)
            if vq.correction_failed
            else raw_note
        )
        return (
            "Voice quality",
            f"no preferred metric above {HIGH_F0_SUPPRESSION_HZ:.0f} Hz",
            combined_note,
        )

    correction_note = _CORRECTION_FAILED_NOTE if vq.correction_failed else None
    value = vq.preferred_value()
    if value is not None:
        return (
            _label_for_preferred_metric(result),
            f"{value:.1f} dB",
            correction_note,
        )

    if result.spectral_tilt is not None:
        return (
            "Spectral tilt (H1-H2)",
            f"{result.spectral_tilt:.1f} dB",
            correction_note,
        )
    return ("Voice quality", "unavailable", correction_note)
