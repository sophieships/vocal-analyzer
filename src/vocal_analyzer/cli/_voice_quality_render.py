"""Shared voice-quality render helper used by both Rich and HTML renderers.

``cli/display.py`` (live terminal and markdown) and ``cli/html_report.py``
both need to format the same ``VoiceQualityResult`` payload. Keeping a single
source of truth here means any new suppression rule, correction-failure note,
or low-sample-rate placeholder only has to be added once and both surfaces
pick it up.

The helper emits four distinct row states:

1. **Preferred metric row** — a numeric value plus its metric label
   (``H1*-A3*``, ``corrected H1*-H2*``, or ``raw H1-H2``),
   with an optional
   ``correction_failed`` note when the corrected pipeline crashed but the
   raw fallback is still usable.
2. **High-F0 suppression row** — the "no preferred metric above N Hz"
   placeholder whenever ``raw_h1_h2_suppressed_at_high_f0=True``, always
   paired with a compatibility-retention note and optionally extended with
   a suppression-aware correction-failed phrase.
3. **Low-sample-rate skip row** — ``"skipped — sample rate below 16 kHz"``
   whenever the analyzer bypassed the voice-quality pipeline entirely
   because the sample rate is below ``LOW_SAMPLE_RATE_SKIP_HZ``.
4. **Unavailable fallback** — a plain ``"unavailable"`` row used when
   ``voice_quality`` is ``None`` on a normal-sample-rate recording and no
   legacy ``spectral_tilt`` is present, or when a structured result exists
   but produced no numeric value and has no legacy fallback.
"""

from __future__ import annotations

from vocal_analyzer.engine.constants import LOW_SAMPLE_RATE_SKIP_HZ
from vocal_analyzer.models.acoustics import HIGH_F0_SUPPRESSION_HZ
from vocal_analyzer.models.results import AnalysisResult

_CORRECTION_FAILED_NOTE = "Corrected H1-H2 / H1-A3 pipeline failed; showing raw H1-H2 fallback."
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
    """Concatenate two note fragments with a single space separator.

    ``addition`` must be a non-empty string; callers that may not have a
    second fragment to append should short-circuit before calling this.
    """
    if base is None or base == "":
        return addition
    return f"{base} {addition}"


def voice_quality_render_parts(
    result: AnalysisResult,
) -> tuple[str, str, str | None]:
    """Return ``(label, value_text, optional_note)`` for one voice-quality row.

    The returned tuple represents any of the four row states documented in
    this module's docstring: preferred metric, high-F0 suppression, low-SR
    skip, or unavailable fallback. Renderers display ``label`` and
    ``value_text`` inline and the optional ``note`` as dimmed secondary
    text; the helper is responsible for all phrasing decisions (including
    picking the suppression-aware correction-failed copy) so the two
    renderers stay in lock-step.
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


def format_hnr(result: AnalysisResult) -> str:
    """Format available harmonicity without inventing a zero measurement."""
    value = result.harmonicity.mean_hnr_db
    return f"{value:.1f} dB" if value is not None else "unavailable"
