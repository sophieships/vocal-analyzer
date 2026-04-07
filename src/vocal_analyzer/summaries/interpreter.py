"""Plain-English interpretation of analysis results.

Maps numeric acoustic measurements to actionable insights that don't require
an acoustics background to understand.
"""

from __future__ import annotations

from dataclasses import dataclass

from vocal_analyzer.engine.analyzer import LOW_SAMPLE_RATE_SKIP_HZ
from vocal_analyzer.engine.voice_quality import HIGH_F0_SUPPRESSION_HZ
from vocal_analyzer.models.ranges import (
    FORMANT_DISPERSION_RANGES,
    PITCH_RANGES,
)
from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.summaries.metric_registry import (
    MetricDisplay,
    build_metric_displays,
)


@dataclass
class Insight:
    """A single interpretive insight about one metric."""

    metric_name: str
    value: float
    unit: str
    explanation: str
    suggestion: str
    classification: str = ""


def _feminine_pitch_floor_text() -> str:
    return f"{PITCH_RANGES.feminine.low:.0f} Hz"


def _androgynous_pitch_band_text() -> str:
    return (
        f"{PITCH_RANGES.androgynous.low:.0f}-"
        f"{PITCH_RANGES.feminine.low:.0f} Hz"
    )


def _feminine_practice_band_text() -> str:
    """Comfortable practice band sitting just inside the feminine range.

    Sourced from ``PITCH_RANGES.feminine.low`` so the copy stays in sync if
    the floor is ever revised, and offset so the lower bound stays strictly
    above ``HIGH_F0_SUPPRESSION_HZ`` — a practice target below the suppression
    threshold would steer users into the exact pitch range where the
    voice-quality measures they see in the same report stop being reliable.
    """
    feminine_low = PITCH_RANGES.feminine.low
    return f"{feminine_low + 15:.0f}-{feminine_low + 35:.0f} Hz"


def _pitch_suggestion(classification: str, median: float) -> str:
    if classification == "feminine":
        return (
            "Your pitch is in the feminine perceptual range. Keep pairing that "
            "with resonance shaping, since listeners respond more reliably to "
            "the combination than to either cue alone."
        )
    elif classification == "androgynous":
        return (
            f"Your pitch is in the androgynous range at {median:.0f} Hz. "
            f"If your goal is a more feminine read, aim for a habitual speaking pitch "
            f"above {_feminine_pitch_floor_text()}. If your goal is more neutral or "
            "lower, this band can still be a useful reference point. Pitch is one "
            "major cue, but pitch and resonance both matter, so it helps to build both "
            f"together. Try reading aloud while targeting {_feminine_practice_band_text()}, "
            "but prioritize comfort over hitting a number."
        )
    else:
        return (
            f"Your pitch is in the masculine range at {median:.0f} Hz. "
            "If your goal is a higher perceived pitch, move gradually toward the "
            f"{_androgynous_pitch_band_text()} androgynous zone while also working "
            "on brighter resonance. If your goal is different, use this as a "
            "reference point rather than a target."
        )


def _percentile_text(position: float) -> str:
    percentile = round(position * 100)
    if 11 <= percentile % 100 <= 13:
        suffix = "th"
    elif percentile % 10 == 1:
        suffix = "st"
    elif percentile % 10 == 2:
        suffix = "nd"
    elif percentile % 10 == 3:
        suffix = "rd"
    else:
        suffix = "th"
    return (
        f"sits at about the {percentile}{suffix} percentile "
        f"of this tool's displayed range"
    )


def _resonance_suggestion(
    dispersion_class: str,
    pitch_class: str,
    *,
    vtl_cm: float | None,
) -> str:
    if dispersion_class == "feminine":
        return (
            "Your resonance spacing is reading feminine. If that matches your goal, "
            "keep building the same forward, bright shaping without strain. If it "
            "doesn't, use this as a reference point rather than a target."
        )
    if pitch_class in ("androgynous", "feminine") and dispersion_class == "masculine":
        return (
            "Your pitch is ahead of your resonance spacing. That is common: pitch and "
            "resonance do not automatically move together. If you want a brighter "
            "overall read, focus on more forward resonance and lighter vowel shaping so "
            "the whole tract sounds shorter, not just higher."
        )
    if dispersion_class == "androgynous":
        return (
            "Your resonance spacing is in the androgynous range. If you want a brighter "
            "or shorter-tract read, keep practicing forward placement, lighter back-vowel "
            "shaping, and gentle larynx-height work only within a comfortable range. If "
            "anything feels strained, back off and consider working with a "
            "speech-language pathologist."
        )
    vtl_note = (
        f" Your estimated vocal tract length is about {vtl_cm:.1f} cm, which gives you "
        "a concrete way to track this over time."
        if vtl_cm is not None
        else ""
    )
    return (
        "Your resonance spacing is in the masculine range. Resonance is shaped by "
        "the apparent length of the vocal tract and by how forward and bright your "
        "vowels are. Pitch and resonance do not automatically move together, so work "
        "on those resonance targets gradually rather than forcing them. If anything "
        "feels strained, back off and consider working with a speech-language "
        "pathologist."
        + vtl_note
    )


def _raw_formant_explanation(result: AnalysisResult) -> str:
    """Describe raw formant outputs without treating them as gender categories."""
    whole = result.formants.whole_recording
    per_vowel = result.formants.per_vowel
    if whole is None and per_vowel is None:
        return ""
    if whole is not None and per_vowel is not None:
        n_segs = len(result.formants.vowel_segments)
        return (
            "Whole-recording raw formants are shown for continuity, and per-vowel detail "
            f"adds {n_segs} vowel segment{'s' if n_segs != 1 else ''}. Individual F1/F2/F3 "
            "values are descriptive only because they depend strongly on which vowels were spoken."
        )
    if whole is not None:
        return (
            "Raw whole-recording F1/F2/F3 values are descriptive only. They remain useful "
            "for continuity and reference, but they are strongly vowel-dependent."
        )
    return (
        "This saved result has per-vowel raw formant detail only. Those values are useful "
        "for descriptive resonance inspection, but they are not used here as gender categories."
    )


def _dispersion_unavailable_explanation() -> str:
    """Explain why whole-recording resonance could not be classified."""
    return (
        "Whole-recording formants were extracted, but fewer than 3 usable formants were "
        "available for reliable formant-dispersion and VTL estimation. Resonance is shown "
        "descriptively only for this result."
    )


_METRIC_LABELS = {
    "h1_a3": "H1*-A3*",
    "corrected_h1_h2": "corrected H1*-H2*",
    "raw_h1_h2": "raw H1-H2",
}


def _voice_quality_metric_label(result: AnalysisResult) -> str:
    """Return the display label for the active voice-quality metric."""
    vq = result.voice_quality
    if vq is None:
        return "raw H1-H2"
    if vq.preferred_metric is not None:
        return _METRIC_LABELS[vq.preferred_metric]
    if vq.h1_a3_db is not None:
        return _METRIC_LABELS["h1_a3"]
    if vq.corrected_h1_h2_db is not None:
        return _METRIC_LABELS["corrected_h1_h2"]
    return _METRIC_LABELS["raw_h1_h2"]


def _voice_quality_value(result: AnalysisResult) -> float | None:
    """Return the preferred voice-quality value, or None when unavailable."""
    if result.voice_quality is not None:
        return result.voice_quality.preferred_value()
    return None


def _voice_quality_is_suppressed(result: AnalysisResult) -> bool:
    return bool(
        result.voice_quality is not None
        and result.voice_quality.raw_h1_h2_suppressed_at_high_f0
    )


def _voice_quality_correction_failed(result: AnalysisResult) -> bool:
    return bool(
        result.voice_quality is not None and result.voice_quality.correction_failed
    )


def _voice_quality_suggestion(result: AnalysisResult) -> str:
    suggestion = (
        "Voice quality is shown descriptively here. A lighter source quality can read "
        "as breathier, but breathiness is not recommended as a training target on its own."
    )
    if result.pitch.median > HIGH_F0_SUPPRESSION_HZ:
        return (
            suggestion
            + " At higher F0 values, these measures lose some gender-discrimination power, "
            "so treat them as supporting context rather than a target."
        )
    return suggestion


def _hnr_clarity_suggestion(value: float) -> str:
    if value >= 25.0:
        return (
            "Your HNR suggests strong harmonic clarity. Keep the same easy support and "
            "avoid over-darkening or over-breathing the sound."
        )
    if value >= 18.0:
        return (
            "Your HNR suggests moderate vocal clarity. If you want a cleaner tone, try "
            "steady airflow and easy, consistent closure rather than pushing volume."
        )
    return (
        "Your HNR suggests the signal is fairly noisy or rough. Gentle breath-support "
        "work and relaxed phonation can help improve clarity."
    )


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
        # In the suppressed branch no value is shown, so a generic "value shown
        # is a best-effort raw fallback" note would contradict the narrative.
        correction_failed_note = (
            " The corrected H1-H2 / H1-A3 pipeline also failed for this recording."
            if failed
            else ""
        )
        return (
            "Voice-quality detail is limited for this result because median F0 is "
            f"above {HIGH_F0_SUPPRESSION_HZ:.0f} Hz and no corrected measure was "
            "available to feature here."
            + raw_note
            + correction_failed_note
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
        f"Voice quality is described with {_voice_quality_metric_label(result)} at "
        f"{value:.1f} dB."
    )
    if result.pitch.median > HIGH_F0_SUPPRESSION_HZ:
        note += (
            f" Because median F0 is above {HIGH_F0_SUPPRESSION_HZ:.0f} Hz, treat "
            "that value cautiously as a descriptive measure rather than a strong "
            "classification cue."
        )
    note += correction_failed_note
    return note


def _variability_suggestion(std_dev_semitones: float) -> str:
    if std_dev_semitones < 2.0:
        return (
            "Your pitch movement is fairly compact. If you want a more expressive "
            "speaking style, practice adding a bit more rise and fall to phrases."
        )
    if std_dev_semitones < 4.0:
        return (
            "Your pitch movement is moderately expressive. That's a healthy middle "
            "ground for conversational speech."
        )
    return (
        "Your pitch movement is quite expressive. Keep an eye on comfort and "
        "consistency so the extra variation still feels easy to sustain."
    )


def _displays_by_key(displays: list[MetricDisplay]) -> dict[str, MetricDisplay]:
    return {display.key: display for display in displays}


def interpret_result(result: AnalysisResult) -> list[Insight]:
    """Generate plain-English insights from analysis results.

    Numeric values and gender classifications are sourced from the canonical
    :func:`build_metric_displays` registry — coaching strings are layered on
    top via the helpers above. Keeping the registry as the single source of
    truth means the dashboard, HTML report, and Markdown report cannot drift
    from the values shown in the legacy ``Insight`` objects.
    """
    insights = []
    displays = _displays_by_key(build_metric_displays(result))

    for warning in result.measurement_warnings:
        insights.append(Insight(
            metric_name="Measurement Warning",
            value=0.0,
            unit="",
            explanation=warning,
            suggestion="",
        ))

    # Pitch (F0) — value and classification come from the registry.
    f0_display = displays["f0"]
    pitch_class = f0_display.classification
    insights.append(Insight(
        metric_name=PITCH_RANGES.metric_name,
        value=f0_display.value if f0_display.value is not None else result.pitch.median,
        unit=PITCH_RANGES.unit,
        classification=pitch_class,
        explanation=(
            f"Your median speaking pitch is {result.pitch.median:.0f} Hz "
            f"(range: {result.pitch.min:.0f}-{result.pitch.max:.0f} Hz) and "
            f"{_percentile_text(PITCH_RANGES.position(result.pitch.median))}. "
            "Pitch is only one dimension of a multi-dimensional perception space."
        ),
        suggestion=_pitch_suggestion(pitch_class, result.pitch.median),
    ))

    # Pitch variability
    if result.pitch.std_dev_semitones is not None:
        insights.append(Insight(
            metric_name="Pitch Expressiveness",
            value=result.pitch.std_dev_semitones,
            unit="ST",
            explanation=(
                f"Your pitch varies by about {result.pitch.std_dev_semitones:.1f} semitones "
                "around your median pitch."
            ),
            suggestion=_variability_suggestion(result.pitch.std_dev_semitones),
        ))

    # Classify resonance using whole-recording, vowel-independent formant
    # dispersion, while leaving raw formants descriptive only. Both the
    # value and classification come from the registry.
    whole = result.formants.whole_recording
    dispersion_display = displays.get("formant_dispersion")
    if dispersion_display is not None and whole is not None:
        dispersion_value = dispersion_display.value or 0.0
        dispersion_class = dispersion_display.classification
        explanation = (
            f"Your whole-recording formant dispersion is {dispersion_value:.1f} Hz. "
            "This is a vowel-independent estimate of resonance spacing, so it is a better "
            "gender-perception proxy than raw F2. It "
            f"{_percentile_text(FORMANT_DISPERSION_RANGES.position(dispersion_value))}."
        )
        if whole.vtl_cm is not None:
            explanation += (
                " That corresponds to an estimated vocal tract length of about "
                f"{whole.vtl_cm:.2f} cm."
            )

        insights.append(Insight(
            metric_name=FORMANT_DISPERSION_RANGES.metric_name,
            value=dispersion_value,
            unit=FORMANT_DISPERSION_RANGES.unit,
            classification=dispersion_class,
            explanation=explanation,
            suggestion=_resonance_suggestion(
                dispersion_class,
                pitch_class,
                vtl_cm=whole.vtl_cm,
            ),
        ))
        if whole.vtl_cm is not None:
            insights.append(Insight(
                metric_name="Estimated Vocal Tract Length",
                value=whole.vtl_cm,
                unit="cm",
                explanation=(
                    f"Estimated vocal tract length is {whole.vtl_cm:.2f} cm. Lower values "
                    "usually reflect a shorter apparent tract and brighter resonance."
                ),
                suggestion="",
            ))
    elif whole is not None:
        insights.append(Insight(
            metric_name="Resonance Classification",
            value=whole.f2_median,
            unit="Hz",
            explanation=_dispersion_unavailable_explanation(),
            suggestion="",
        ))

    raw_formant_explanation = _raw_formant_explanation(result)
    if raw_formant_explanation:
        formants = result.formants.primary_aggregate()
        if formants is not None:
            insights.append(Insight(
                metric_name="Raw Formant Display",
                value=formants.f2_median,
                unit="Hz",
                explanation=raw_formant_explanation,
                suggestion="",
            ))

    voice_quality_value = _voice_quality_value(result)
    if voice_quality_value is not None:
        explanation = (
            f"Your {_voice_quality_metric_label(result)} value is {voice_quality_value:.1f} dB. "
            "This voice-quality measure is shown descriptively rather than as a gender category."
        )
        if result.pitch.median > HIGH_F0_SUPPRESSION_HZ:
            explanation += (
                f" Because your median F0 is above {HIGH_F0_SUPPRESSION_HZ:.0f} Hz, "
                "published work suggests this measure becomes less reliable for "
                "gender discrimination."
            )
        insights.append(Insight(
            metric_name="Voice Quality",
            value=voice_quality_value,
            unit="dB",
            explanation=explanation,
            suggestion=_voice_quality_suggestion(result),
        ))
    # HNR remains descriptive only as a clarity/noise context metric.
    insights.append(Insight(
        metric_name="Voice Clarity (HNR)",
        value=result.harmonicity.mean_hnr_db,
        unit="dB",
        explanation=(
            f"Your harmonics-to-noise ratio is {result.harmonicity.mean_hnr_db:.1f} dB. "
            "This is shown descriptively as a clarity/noise measure, not as a gender category."
        ),
        suggestion=_hnr_clarity_suggestion(result.harmonicity.mean_hnr_db),
    ))

    return insights


def generate_summary(result: AnalysisResult, insights: list[Insight]) -> str:
    """Generate a brief overall summary paragraph."""
    pitch_class = PITCH_RANGES.classify(result.pitch.median)
    whole = result.formants.whole_recording
    per_vowel = result.formants.per_vowel
    dispersion_value = whole.formant_dispersion_hz if whole is not None else None
    dispersion_class = (
        FORMANT_DISPERSION_RANGES.classify(dispersion_value)
        if dispersion_value is not None
        else None
    )

    parts = []

    # Lead with the most impactful finding
    if whole is None and per_vowel is None:
        if pitch_class == "feminine":
            parts.append(
                f"Your pitch ({result.pitch.median:.0f} Hz) is in the feminine range. "
                "We couldn't extract usable formant data from this recording, so resonance "
                "guidance is unavailable for this run."
            )
        elif pitch_class == "androgynous":
            parts.append(
                f"Your pitch ({result.pitch.median:.0f} Hz) is in the androgynous range. "
                "Use a longer voiced sample if you want resonance to be measured reliably "
                "on the same run."
            )
        else:
            parts.append(
                f"Your pitch ({result.pitch.median:.0f} Hz) is currently in the masculine range. "
                "We couldn't extract usable formant data from this recording, so resonance "
                "guidance is unavailable for this run."
            )
    elif whole is None:
        if pitch_class == "feminine":
            parts.append(
                f"Your pitch ({result.pitch.median:.0f} Hz) is in the feminine range. "
                "This saved result predates whole-recording dispersion/VTL, so resonance is "
                "shown descriptively only here."
            )
        elif pitch_class == "androgynous":
            parts.append(
                f"Your pitch ({result.pitch.median:.0f} Hz) is in the androgynous range. "
                "This legacy result's resonance values are descriptive only because it "
                "predates whole-recording dispersion/VTL."
            )
        else:
            parts.append(
                f"Your pitch ({result.pitch.median:.0f} Hz) is currently in the masculine range. "
                "This saved result predates whole-recording dispersion/VTL, so resonance is "
                "shown descriptively only here."
            )
    elif dispersion_class is None:
        if pitch_class == "feminine":
            parts.append(
                f"Your pitch ({result.pitch.median:.0f} Hz) is in the feminine range. "
                "Whole-recording formants are present, but there were not enough usable "
                "formants to classify resonance spacing reliably in this result."
            )
        elif pitch_class == "androgynous":
            parts.append(
                f"Your pitch ({result.pitch.median:.0f} Hz) is in the androgynous range. "
                "This run's resonance values are descriptive only because there were not "
                "enough usable formants to classify resonance spacing reliably."
            )
        else:
            parts.append(
                f"Your pitch ({result.pitch.median:.0f} Hz) is currently in the masculine range. "
                "Pitch and resonance work together, so building both gradually is key even "
                "when this run cannot classify resonance spacing reliably."
            )
    else:
        if pitch_class == "feminine" and dispersion_class == "feminine":
            parts.append(
                "Your pitch and resonance spacing are both reading in the feminine range."
            )
        elif pitch_class == "feminine" and dispersion_class != "feminine":
            parts.append(
                f"Your pitch ({result.pitch.median:.0f} Hz) is in the feminine range, "
                f"but your resonance spacing is still reading {dispersion_class}. "
                "Pitch and resonance do not automatically move together, so those two "
                "cues may still be moving at different rates."
            )
        elif pitch_class == "androgynous":
            parts.append(
                f"Your pitch ({result.pitch.median:.0f} Hz) is in the androgynous range. "
                "Read that alongside the resonance result, because pitch and resonance "
                "do not automatically move together."
            )
        else:
            parts.append(
                f"Your pitch ({result.pitch.median:.0f} Hz) is currently in the masculine range. "
                "Pitch and resonance work together, so building both gradually is key."
            )

    parts.append(f"\n\n{_voice_quality_summary_note(result)}")

    if result.measurement_warnings:
        parts.append(
            "\n\nMeasurement cautions: "
            + " ".join(result.measurement_warnings)
        )

    # Voicing quality note
    if result.pitch.percentage_voiced < 0.5:
        parts.append(
            f"\n\nNote: Only {result.pitch.percentage_voiced:.0%} of this recording "
            "contained voiced speech. For more accurate results, try recording "
            "continuous speech or sustained vowels with fewer pauses."
        )

    # Formant methodology note
    if result.formants.whole_recording is not None and result.formants.per_vowel is not None:
        n_segs = len(result.formants.vowel_segments)
        n_classes = len(result.formants.vowel_summaries)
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
                f" This recording included {n_classes} vowel "
                f"class{'es' if n_classes != 1 else ''}; for broader resonance "
                "comparisons, multi-vowel speech samples typically give more "
                "representative dispersion estimates than narrow vowel samples. "
                "If this was a deliberate sustained vowel, the per-vowel readings "
                "still reflect what was spoken."
            )
    elif result.formants.per_vowel is not None:
        n_segs = len(result.formants.vowel_segments)
        n_classes = len(result.formants.vowel_summaries)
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

    return "".join(parts)
