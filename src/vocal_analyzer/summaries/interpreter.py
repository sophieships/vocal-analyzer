"""Plain-English summary of analysis results.

Historically this module also produced a coaching ``Insight`` payload with
explanation + suggestion strings for every metric. The dashboard redesign
removed those coaching surfaces (the web dashboard, HTML report, and
Markdown report all show data + tooltips now), so the only thing left here
is :func:`generate_summary` — a short data-only paragraph that synthesises
pitch, resonance, and voice-quality findings into a single overview.

Numeric metric values still flow through
:func:`vocal_analyzer.summaries.metric_registry.build_metric_displays`,
which is the canonical source of truth for the dashboard, HTML report,
and Markdown report.
"""

from __future__ import annotations

from collections.abc import Sequence

from vocal_analyzer.engine.analyzer import LOW_SAMPLE_RATE_SKIP_HZ
from vocal_analyzer.engine.voice_quality import HIGH_F0_SUPPRESSION_HZ
from vocal_analyzer.models.profiles import (
    PITCH_METRIC,
    RESONANCE_METRIC,
    VoiceGoalProfile,
    get_profile,
)
from vocal_analyzer.models.results import AnalysisResult, MetricEvidence

# Display strings for the token reason codes emitted by
# ``_build_metric_evidence``. These are the same short phrases used in
# summary-suffix rendering and CLI badges so all surfaces agree on how a
# reason reads. New reason codes default to a readable slug; only
# override here when the default is awkward.
_REASON_DISPLAY: dict[str, str] = {
    "low_snr": "low SNR",
    "high_f0_burg_instability": "high F0 above 200 Hz",
    "source_filter_coupling": "F0 close to F1",
    "sample_rate_below_16khz": "sample rate below 16 kHz",
    "insufficient_usable_formants": "fewer than 3 usable formants",
    "high_f0_suppression": "high F0 above the suppression threshold",
    "correction_failed": "H1-H2 correction fell back",
    "voice_quality_extraction_failed": "voice-quality extraction failed",
}


def _render_reasons(reasons: Sequence[str]) -> str:
    """Render reason token codes as a comma-separated display string."""
    return ", ".join(_REASON_DISPLAY.get(reason, reason.replace("_", " ")) for reason in reasons)


def _confidence_suffix(evidence: MetricEvidence | None) -> str:
    """Return a parenthetical confidence-note suffix, or empty string."""
    if evidence is None or evidence.confidence == "high":
        return ""
    if not evidence.reasons:
        return f" ({evidence.confidence} confidence)"
    return f" ({evidence.confidence} confidence: {_render_reasons(evidence.reasons)})"


_VOICE_QUALITY_LABELS = {
    "residual_h1": "residual H1*",
    "h1_a3": "H1*-A3*",
    "corrected_h1_h2": "corrected H1*-H2*",
    "raw_h1_h2": "raw H1-H2",
}


def _dispersion_unavailable_explanation() -> str:
    """Explain why the whole-recording resonance proxy could not be overlaid."""
    return (
        "Whole-recording formants were extracted, but fewer than 3 usable formants were "
        "available for reliable formant-dispersion and VTL estimation. The resonance "
        "proxy is shown descriptively only for this result."
    )


def _reference_band_phrase(label: str) -> str:
    """Name a reference band without implying a judgement of the speaker.

    The phrasing deliberately says "reference band" rather than "range" and
    says a value "falls within" a band rather than "is in" one, because the
    bands are overlays used to contextualize acoustic cues, not classifications
    of the person being analyzed.
    """
    return f"the current {label}-labeled reference band"


def _pitch_reference_sentence(median_hz: float, label: str) -> str:
    """Describe where a median F0 falls within its reference band."""
    return f"Your median F0 ({median_hz:.0f} Hz) falls within {_reference_band_phrase(label)}."


def _tracking_only_lead(result: AnalysisResult) -> str:
    """Build a value-only lead paragraph for the tracking-only profile.

    The active profile suppresses reference-band classification entirely, so
    the prose names the measured values and explicitly says no overlay was
    applied. Downstream paragraphs (voice quality, confidence, methodology)
    are band-agnostic and remain unchanged.
    """
    median = result.pitch.median
    whole = result.formants.whole_recording
    dispersion = whole.formant_dispersion_hz if whole is not None else None

    sentences = [f"Your median F0 is {median:.0f} Hz."]
    if dispersion is not None:
        sentences.append(
            f"Your whole-recording resonance proxy (formant dispersion) is {dispersion:.0f} Hz."
        )
    sentences.append(
        "The tracking-only profile is active, so values are shown without a reference-band overlay."
    )
    return " ".join(sentences)


def _voice_quality_metric_label(result: AnalysisResult) -> str:
    """Return the display label for the active voice-quality metric."""
    vq = result.voice_quality
    if vq is None:
        return "raw H1-H2"
    if vq.preferred_metric is not None:
        return _VOICE_QUALITY_LABELS[vq.preferred_metric]
    if vq.residual_h1_db is not None:
        return _VOICE_QUALITY_LABELS["residual_h1"]
    if vq.h1_a3_db is not None:
        return _VOICE_QUALITY_LABELS["h1_a3"]
    if vq.corrected_h1_h2_db is not None:
        return _VOICE_QUALITY_LABELS["corrected_h1_h2"]
    return _VOICE_QUALITY_LABELS["raw_h1_h2"]


def _voice_quality_value(result: AnalysisResult) -> float | None:
    """Return the preferred voice-quality value, or ``None`` when unavailable."""
    if result.voice_quality is not None:
        return result.voice_quality.preferred_value()
    return None


def _voice_quality_is_suppressed(result: AnalysisResult) -> bool:
    return bool(
        result.voice_quality is not None and result.voice_quality.raw_h1_h2_suppressed_at_high_f0
    )


def _voice_quality_correction_failed(result: AnalysisResult) -> bool:
    return bool(result.voice_quality is not None and result.voice_quality.correction_failed)


def _voice_quality_summary_note(result: AnalysisResult) -> str:
    """Return one brief voice-quality note for the overall summary."""
    value = _voice_quality_value(result)
    failed = _voice_quality_correction_failed(result)
    if _voice_quality_is_suppressed(result):
        raw_value = result.voice_quality.raw_h1_h2_db if result.voice_quality is not None else None
        raw_note = (
            f" Raw H1-H2 ({raw_value:.1f} dB) was retained for compatibility."
            if raw_value is not None
            else ""
        )
        correction_failed_note = (
            " The corrected H1-H2 / H1-A3 pipeline also failed for this recording."
            if failed
            else ""
        )
        return (
            "Voice-quality detail is limited for this result because median F0 is "
            f"above {HIGH_F0_SUPPRESSION_HZ:.0f} Hz and no corrected measure was "
            "available to feature here." + raw_note + correction_failed_note
        )
    correction_failed_note = (
        " Note: the corrected H1-H2 / H1-A3 pipeline failed for this recording, "
        "so the value shown is a best-effort raw fallback."
        if failed
        else ""
    )
    if value is None:
        if result.audio_info.sample_rate < LOW_SAMPLE_RATE_SKIP_HZ:
            return (
                "Voice-quality detail was skipped for this result because the "
                f"recording's sample rate is below {LOW_SAMPLE_RATE_SKIP_HZ // 1000} kHz; "
                "record at 16 kHz or higher to see H1-H2 / H1-A3 measures."
            )
        return (
            "Voice-quality detail is unavailable for this result because no usable "
            "H1/H2-based measure could be extracted."
        )
    note = (
        f"Voice quality is described with {_voice_quality_metric_label(result)} at {value:.1f} dB."
    )
    if result.pitch.median > HIGH_F0_SUPPRESSION_HZ:
        note += (
            f" Because median F0 is above {HIGH_F0_SUPPRESSION_HZ:.0f} Hz, treat "
            "that value cautiously as a descriptive measure rather than a strong "
            "classification cue."
        )
    note += correction_failed_note
    return note


def _classification_aware_lead(
    result: AnalysisResult,
    pitch_class: str,
    dispersion_class: str | None,
    whole: object | None,
    per_vowel: object | None,
) -> str:
    """Build a classification-aware lead paragraph.

    The branches describe where measured cues fall within reference bands —
    they do not classify the speaker. ``dispersion_class`` is ``None`` when
    no usable formant data is available *or* when the active profile does
    not classify resonance.
    """
    pitch_sentence = _pitch_reference_sentence(result.pitch.median, pitch_class)
    if whole is None and per_vowel is None:
        if pitch_class == "androgynous":
            return (
                f"{pitch_sentence} "
                "Use a longer voiced sample if you want the resonance proxy to be "
                "measured reliably on the same run."
            )
        return (
            f"{pitch_sentence} "
            "We couldn't extract usable formant data from this recording, so "
            "resonance-proxy guidance is unavailable for this run."
        )
    if whole is None:
        if pitch_class == "androgynous":
            return (
                f"{pitch_sentence} "
                "This legacy result's resonance-proxy values are descriptive only "
                "because it predates whole-recording dispersion/VTL."
            )
        return (
            f"{pitch_sentence} "
            "This saved result predates whole-recording dispersion/VTL, so the "
            "resonance proxy is shown descriptively only here."
        )
    if dispersion_class is None:
        if pitch_class == "masculine":
            return (
                f"{pitch_sentence} "
                "Pitch and resonance work together, so building both gradually is "
                "key even when this run cannot overlay the resonance-proxy band "
                "reliably."
            )
        return (
            f"{pitch_sentence} "
            "Whole-recording formants are present, but there were not enough "
            "usable formants to overlay the resonance-proxy band reliably in "
            "this result."
        )
    dispersion_sentence = (
        "Your whole-recording resonance proxy also falls within "
        f"{_reference_band_phrase(dispersion_class)}."
    )
    if pitch_class == dispersion_class:
        return (
            f"Your median F0 ({result.pitch.median:.0f} Hz) and whole-recording "
            f"resonance proxy both fall within "
            f"{_reference_band_phrase(pitch_class)}. "
            "Because resonance is estimated from whole-recording formant "
            "spacing, treat it as a descriptive size/resonance cue rather than "
            "a definitive perception result."
        )
    if pitch_class == "androgynous":
        return (
            f"{pitch_sentence} {dispersion_sentence} "
            "Read those cues alongside each other, because pitch and the "
            "resonance proxy do not automatically move together."
        )
    if pitch_class == "feminine":
        return (
            f"{pitch_sentence} "
            "Your whole-recording resonance proxy, however, still falls within "
            f"{_reference_band_phrase(dispersion_class)}. "
            "Pitch and the resonance proxy do not automatically move together, "
            "so those two cues may be moving at different rates."
        )
    return (
        f"{pitch_sentence} {dispersion_sentence} "
        "Pitch and resonance work together, so building both gradually is key."
    )


def generate_summary(
    result: AnalysisResult, profile: VoiceGoalProfile | None = None
) -> str:
    """Generate a brief data-only summary paragraph for an analysis result.

    The summary respects ``result.goal_profile``. A profile with no metrics
    in ``classify_metrics`` (e.g. ``custom_tracking_only``) emits a value-
    only lead paragraph and skips reference-band language. Reference
    profiles use their selected band data — today, all reference profiles
    share band values, so only labels and target differ.

    ``profile`` overrides the profile the classification language is built
    from. It defaults to the analysis-time profile (``result.goal_profile``),
    but the web read path passes the *live resolved* profile so a saved
    session's summary reflects the same target bands its metrics were rebuilt
    through (target-band overrides can shift a value across a band edge, and
    the stale summary must not keep the analysis-time classification). See
    ``results_view._result_with_live_metrics`` (#346, extends the #344 funnel).
    """
    if profile is None:
        profile = get_profile(result.goal_profile)
    parts: list[str] = []

    if not profile.classify_metrics:
        parts.append(_tracking_only_lead(result))
        whole = result.formants.whole_recording
        per_vowel = result.formants.per_vowel
    else:
        pitch_bands = profile.metric_targets[PITCH_METRIC]
        pitch_class = pitch_bands.classify(result.pitch.median)
        whole = result.formants.whole_recording
        per_vowel = result.formants.per_vowel
        dispersion_value = whole.formant_dispersion_hz if whole is not None else None
        resonance_bands = profile.metric_targets[RESONANCE_METRIC]
        dispersion_class = (
            resonance_bands.classify(dispersion_value)
            if dispersion_value is not None and RESONANCE_METRIC in profile.classify_metrics
            else None
        )
        parts.append(
            _classification_aware_lead(result, pitch_class, dispersion_class, whole, per_vowel)
        )

    parts.append(f"\n\n{_voice_quality_summary_note(result)}")

    metric_confidence_labels = {
        "pitch": "Pitch",
        "resonance": "Resonance",
        "voice_quality": "Voice quality",
    }
    degraded = [
        (metric_name, result.metric_evidence[metric_name])
        for metric_name in ("pitch", "resonance", "voice_quality")
        if metric_name in result.metric_evidence
        and result.metric_evidence[metric_name].confidence != "high"
    ]
    if degraded:
        lines = [
            f"{metric_confidence_labels[name]}{_confidence_suffix(evidence)}"
            for name, evidence in degraded
        ]
        parts.append("\n\nMeasurement confidence: " + "; ".join(lines) + ".")

    if result.measurement_warnings:
        parts.append("\n\nMeasurement cautions: " + " ".join(result.measurement_warnings))

    # Voicing quality note
    if result.pitch.percentage_voiced < 0.5:
        parts.append(
            f"\n\nNote: Only {result.pitch.percentage_voiced:.0%} of this recording "
            "contained voiced speech. For more accurate results, try recording "
            "continuous speech or sustained vowels with fewer pauses."
        )

    # Formant methodology note. When PerVowelEvidence is populated
    # (Commit 18 onward) its segment_count / vowel_class_count are the
    # source of truth; legacy payloads fall back to counting the raw
    # lists so pre-evidence history entries continue to render.
    per_vowel = result.formants.per_vowel
    pv_evidence = per_vowel.evidence if per_vowel is not None else None
    if result.formants.whole_recording is not None and per_vowel is not None:
        n_segs = (
            pv_evidence.segment_count
            if pv_evidence is not None
            else len(result.formants.vowel_segments)
        )
        n_classes = (
            pv_evidence.vowel_class_count
            if pv_evidence is not None
            else len(result.formants.vowel_summaries)
        )
        parts.append(
            "\n\nNote: Whole-recording formants remain the continuity baseline for "
            "history and benchmark comparisons."
        )
        parts.append(
            f" Per-vowel analysis also found {n_segs} vowel segment"
            f"{'s' if n_segs != 1 else ''} across {n_classes} vowel "
            f"class{'es' if n_classes != 1 else ''}. Raw F1/F2/F3 values are shown "
            "descriptively only because individual vowels strongly affect them."
        )
        if n_classes < 3 and result.audio_info.duration_seconds >= 3.0:
            parts.append(
                f" Narrow coverage: this recording included {n_classes} vowel "
                f"class{'es' if n_classes != 1 else ''}. For broader resonance "
                "comparisons, multi-vowel speech samples typically give more "
                "representative dispersion estimates than narrow vowel samples. "
                "If this was a deliberate sustained vowel, the per-vowel readings "
                "still reflect what was spoken."
            )
    elif per_vowel is not None:
        n_segs = (
            pv_evidence.segment_count
            if pv_evidence is not None
            else len(result.formants.vowel_segments)
        )
        n_classes = (
            pv_evidence.vowel_class_count
            if pv_evidence is not None
            else len(result.formants.vowel_summaries)
        )
        parts.append(
            f"\n\nFormant values are based on {n_segs} detected vowel "
            f"segment{'s' if n_segs != 1 else ''} across {n_classes} vowel "
            f"class{'es' if n_classes != 1 else ''}, weighted by stability and duration. "
            "This saved result predates whole-recording dispersion/VTL, so the "
            "per-vowel values are descriptive only."
        )
        if n_classes < 3 and result.audio_info.duration_seconds >= 3.0:
            parts.append(
                " For broader resonance comparisons, multi-vowel speech samples "
                "typically give more representative dispersion estimates than "
                "narrow vowel samples. If this was a deliberate sustained vowel, "
                "the per-vowel readings still reflect what was spoken."
            )
    elif result.formants.whole_recording is not None:
        parts.append(
            "\n\nNote: Formant (resonance) values are averaged across the whole recording "
            "for continuity. Raw F1/F2/F3 values still depend on which vowels were spoken, "
            "so they are shown descriptively rather than as gender categories."
        )
        if result.formants.whole_recording.formant_dispersion_hz is None:
            parts.append(f" {_dispersion_unavailable_explanation()}")
    else:
        parts.append(
            "\n\nNote: We couldn't extract usable formant data from this recording, "
            "so resonance guidance is unavailable for this run. Try a longer voiced "
            'sample or a sustained "ahhh" / "eee" vowel.'
        )

    # Habitual lower-pitch limit (Leyns 2024). Descriptive only — no
    # classification, no target. The 5th-percentile excludes occasional
    # creak frames that dominate the raw `min` field, giving a more
    # actionable progress stat for users tracking lower-bound voice
    # changes (in either direction).
    if result.pitch.p5_hz is not None:
        parts.append(
            f"\n\nYour habitual lower pitch limit (excluding occasional creak) "
            f"is around {result.pitch.p5_hz:.0f} Hz."
        )

    return "".join(parts)
