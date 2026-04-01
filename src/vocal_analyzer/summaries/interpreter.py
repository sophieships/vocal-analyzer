"""Plain-English interpretation of analysis results.

Maps numeric acoustic measurements to actionable insights that don't require
an acoustics background to understand.
"""

from __future__ import annotations

from dataclasses import dataclass

from vocal_analyzer.engine.vowel_segments import VOWEL_CLASSES
from vocal_analyzer.models.ranges import (
    F1_RANGES,
    F2_RANGES,
    F3_RANGES,
    HNR_RANGES,
    PITCH_RANGES,
    PITCH_VARIABILITY_RANGES,
)
from vocal_analyzer.models.results import AnalysisResult, FormantAggregate


@dataclass
class Insight:
    """A single interpretive insight about one metric."""

    metric_name: str
    value: float
    unit: str
    classification: str  # "masculine", "androgynous", "feminine"
    explanation: str
    suggestion: str


def _pitch_suggestion(classification: str, median: float) -> str:
    if classification == "feminine":
        return (
            "Your pitch is in the feminine range — nice work! "
            "Focus on maintaining this comfortably without strain."
        )
    elif classification == "androgynous":
        return (
            f"Your pitch is in the androgynous range at {median:.0f} Hz. "
            "To move toward feminine perception, aim for a habitual speaking pitch "
            "above 185 Hz. Try reading aloud while targeting 200-220 Hz, "
            "but prioritize comfort over hitting a number."
        )
    else:
        return (
            f"Your pitch is in the masculine range at {median:.0f} Hz. "
            "Raising pitch is often the first step, but don't force it — "
            "gradual increases with vocal exercises are safer. "
            "Aim to first reach the 155-185 Hz androgynous zone."
        )


def _resonance_suggestion(
    f1_class: str, f2_class: str, pitch_class: str
) -> str:
    if f2_class == "feminine":
        return (
            "Your resonance (F2) is reading feminine — this means your vocal tract "
            "shaping is working well. Keep focusing on that 'bright' forward placement."
        )
    elif pitch_class in ("androgynous", "feminine") and f2_class == "masculine":
        return (
            "Your resonance (F1/F2) is still reading masculine even though your "
            "pitch is higher. This is very common — it usually means you're raising "
            "pitch but not yet shifting resonance forward. Focus on 'brightening' "
            "your voice: think of speaking from behind your front teeth rather "
            "than from your chest. Vowel exercises with /i/ (ee) and /e/ (ay) help."
        )
    elif f2_class == "androgynous":
        return (
            "Your resonance is in the androgynous range. To move further, "
            "practice raising your larynx slightly (swallow and hold the raised position "
            "briefly) and focus on forward vowel placement."
        )
    else:
        return (
            "Your resonance is in the masculine range. Resonance is shaped by "
            "vocal tract length and tongue position. Practice raising your larynx "
            "and using brighter, more forward vowel placement."
        )


def _hnr_suggestion(classification: str, value: float) -> str:
    if classification == "feminine":
        return (
            "Your voice quality (HNR) is in the feminine range — your voice "
            "sounds clear and well-supported."
        )
    elif classification == "androgynous":
        return (
            "Your voice quality is in the androgynous range. "
            "Breath support exercises can help improve clarity."
        )
    else:
        return (
            "Your voice quality (HNR) is reading masculine. This can indicate "
            "breathiness or roughness. Focus on steady breath support and "
            "relaxed phonation."
        )


def _variability_suggestion(classification: str, std_dev: float) -> str:
    if classification == "feminine":
        return (
            "Your pitch variability is in the feminine range — you're using "
            "expressive intonation, which contributes to feminine perception."
        )
    elif classification == "androgynous":
        return (
            "Your intonation is in the androgynous range. Feminine speech tends "
            "to use more pitch variation. Try exaggerating your intonation when "
            "reading aloud — go up and down more than feels natural."
        )
    else:
        return (
            "Your pitch pattern is quite flat, which reads masculine. "
            "Feminine speech typically has more melodic intonation. "
            "Practice reading with exaggerated ups and downs — it'll feel "
            "ridiculous at first, but it trains the habit."
        )


def _primary_formant_aggregate(
    result: AnalysisResult,
) -> tuple[FormantAggregate | None, str]:
    """Return the aggregate we should use for resonance guidance."""
    # Keep this priority order in sync with FormantResult._primary_aggregate.
    if result.formants.whole_recording is not None:
        return (
            FormantAggregate(
                f1_median=result.formants.whole_recording.f1_median,
                f2_median=result.formants.whole_recording.f2_median,
                f3_median=result.formants.whole_recording.f3_median,
            ),
            "whole-recording",
        )
    if result.formants.per_vowel is not None:
        return result.formants.per_vowel.aggregate, "per-vowel"
    return None, "unavailable"


def _vowel_class_label(vowel_class: str) -> str:
    """Return the user-facing label for a vowel class id."""
    return VOWEL_CLASSES.get(vowel_class, {}).get("label", vowel_class)


def interpret_result(result: AnalysisResult) -> list[Insight]:
    """Generate plain-English insights from analysis results."""
    insights = []

    # Pitch (F0)
    pitch_class = PITCH_RANGES.classify(result.pitch.median)
    insights.append(Insight(
        metric_name=PITCH_RANGES.metric_name,
        value=result.pitch.median,
        unit=PITCH_RANGES.unit,
        classification=pitch_class,
        explanation=(
            f"Your median speaking pitch is {result.pitch.median:.0f} Hz "
            f"(range: {result.pitch.min:.0f}-{result.pitch.max:.0f} Hz)."
        ),
        suggestion=_pitch_suggestion(pitch_class, result.pitch.median),
    ))

    # Pitch variability
    var_class = PITCH_VARIABILITY_RANGES.classify(result.pitch.std_dev)
    insights.append(Insight(
        metric_name=PITCH_VARIABILITY_RANGES.metric_name,
        value=result.pitch.std_dev,
        unit=PITCH_VARIABILITY_RANGES.unit,
        classification=var_class,
        explanation=(
            f"Your pitch varies by about {result.pitch.std_dev:.0f} Hz "
            f"around your average."
        ),
        suggestion=_variability_suggestion(var_class, result.pitch.std_dev),
    ))

    # Formants (resonance)
    formants, formant_source = _primary_formant_aggregate(result)
    if formants is not None:
        f1_class = F1_RANGES.classify(formants.f1_median)
        f2_class = F2_RANGES.classify(formants.f2_median)
        f3_class = F3_RANGES.classify(formants.f3_median)

        f2_explanation = (
            f"Your {formant_source} vocal resonance (F2) is at {formants.f2_median:.0f} Hz. "
            "F2 reflects vocal tract shaping and is a key gender perception cue."
        )
        if result.formants.per_vowel is not None:
            n_segs = len(result.formants.vowel_segments)
            n_classes = len(result.formants.vowel_summaries)
            f2_explanation += (
                f" Per-vowel analysis found {n_segs} vowel segment"
                f"{'s' if n_segs != 1 else ''} across {n_classes} vowel "
                f"class{'es' if n_classes != 1 else ''}."
            )

        insights.append(Insight(
            metric_name=F2_RANGES.metric_name,
            value=formants.f2_median,
            unit=F2_RANGES.unit,
            classification=f2_class,
            explanation=f2_explanation,
            suggestion=_resonance_suggestion(f1_class, f2_class, pitch_class),
        ))

        insights.append(Insight(
            metric_name=F1_RANGES.metric_name,
            value=formants.f1_median,
            unit=F1_RANGES.unit,
            classification=f1_class,
            explanation=(
                f"F1 is at {formants.f1_median:.0f} Hz. "
                "This relates to jaw opening and tongue height."
            ),
            suggestion="",  # Covered by the F2 resonance suggestion above
        ))

        insights.append(Insight(
            metric_name=F3_RANGES.metric_name,
            value=formants.f3_median,
            unit=F3_RANGES.unit,
            classification=f3_class,
            explanation=(
                f"F3 is at {formants.f3_median:.0f} Hz. "
                "This relates to vocal tract shape and individuality."
            ),
            suggestion="",  # Less actionable than F1/F2
        ))

    # HNR (voice quality)
    hnr_class = HNR_RANGES.classify(result.harmonicity.mean_hnr_db)
    insights.append(Insight(
        metric_name=HNR_RANGES.metric_name,
        value=result.harmonicity.mean_hnr_db,
        unit=HNR_RANGES.unit,
        classification=hnr_class,
        explanation=(
            f"Your harmonics-to-noise ratio is {result.harmonicity.mean_hnr_db:.1f} dB. "
            "Higher values mean a clearer, less breathy voice."
        ),
        suggestion=_hnr_suggestion(hnr_class, result.harmonicity.mean_hnr_db),
    ))

    return insights


def generate_summary(result: AnalysisResult, insights: list[Insight]) -> str:
    """Generate a brief overall summary paragraph."""
    pitch_class = PITCH_RANGES.classify(result.pitch.median)
    formants, formant_source = _primary_formant_aggregate(result)

    parts = []

    # Lead with the most impactful finding
    if formants is None:
        if pitch_class == "feminine":
            parts.append(
                f"Your pitch ({result.pitch.median:.0f} Hz) is in the feminine range. "
                "We couldn't extract usable formant data from this recording, "
                "so resonance isn't being evaluated here."
            )
        elif pitch_class == "androgynous":
            parts.append(
                f"Your pitch ({result.pitch.median:.0f} Hz) is in the androgynous range. "
                "You're making progress — keep working on consistent pitch elevation."
            )
        else:
            parts.append(
                f"Your pitch ({result.pitch.median:.0f} Hz) is currently in the masculine range. "
                "Pitch and resonance work together, so building both gradually is key."
            )
    else:
        f2_class = F2_RANGES.classify(formants.f2_median)
        if pitch_class == "feminine" and f2_class == "feminine":
            parts.append(
                "Both your pitch and resonance are reading in the feminine range — "
                "great progress!"
            )
        elif pitch_class == "feminine" and f2_class != "feminine":
            parts.append(
                f"Your pitch ({result.pitch.median:.0f} Hz) is in the feminine range, "
                f"but your resonance is still reading {f2_class}. "
                "Resonance work (vocal tract shaping) is your next focus area."
            )
        elif pitch_class == "androgynous":
            parts.append(
                f"Your pitch ({result.pitch.median:.0f} Hz) is in the androgynous range. "
                "You're making progress — keep working on consistent pitch elevation."
            )
        else:
            parts.append(
                f"Your pitch ({result.pitch.median:.0f} Hz) is currently in the masculine range. "
                "Pitch and resonance work together, so building both gradually is key."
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
        per_vowel_f2 = result.formants.per_vowel.aggregate.f2_median
        parts.append(
            "\n\nNote: Whole-recording formants remain the continuity baseline for "
            "history and benchmark comparisons."
        )
        parts.append(
            f" Per-vowel analysis also found {n_segs} vowel segment"
            f"{'s' if n_segs != 1 else ''} across {n_classes} vowel "
            f"class{'es' if n_classes != 1 else ''} with an F2 aggregate of "
            f"{per_vowel_f2:.0f} Hz."
        )
        mixed = [
            s for s in result.formants.vowel_summaries
            if s.classification and s.classification != f2_class
        ]
        if mixed:
            vowel_notes = ", ".join(
                f"{_vowel_class_label(s.vowel_class)} ({s.classification})" for s in mixed
            )
            parts.append(f" Some vowel classes read differently: {vowel_notes}.")
    elif result.formants.per_vowel is not None:
        n_segs = len(result.formants.vowel_segments)
        n_classes = len(result.formants.vowel_summaries)
        f2_class = F2_RANGES.classify(formants.f2_median)
        parts.append(
            f"\n\nFormant values are based on {n_segs} detected vowel "
            f"segment{'s' if n_segs != 1 else ''} across {n_classes} vowel "
            f"class{'es' if n_classes != 1 else ''}, weighted by stability. "
            "This per-vowel analysis is more accurate than a whole-recording average."
        )
        mixed = [
            s for s in result.formants.vowel_summaries
            if s.classification and s.classification != f2_class
        ]
        if mixed:
            vowel_notes = ", ".join(
                f"{_vowel_class_label(s.vowel_class)} ({s.classification})" for s in mixed
            )
            parts.append(
                f" Note: some vowel classes read differently — {vowel_notes}."
            )
    elif formant_source == "whole-recording":
        parts.append(
            "\n\nNote: Formant (resonance) values are averaged across the whole recording "
            "and depend on which vowels were spoken. They provide a rough directional "
            "indicator — for more precise resonance measurement, try recording a "
            'sustained "ahhh" or "eee" sound.'
        )
    else:
        parts.append(
            "\n\nNote: We couldn't extract usable formant data from this recording, "
            "so resonance guidance is unavailable for this run. Try a longer voiced "
            'sample or a sustained "ahhh" / "eee" vowel.'
        )

    return "".join(parts)
