"""Realtime exercise scoring helpers."""

from __future__ import annotations

from math import fabs

from vocal_analyzer.exercises.models import (
    ExerciseDefinition,
    ExerciseFrameScore,
    ExerciseReasonCode,
    ExerciseSessionSummary,
)


def target_value_at(exercise: ExerciseDefinition, timestamp_s: float) -> float:
    """Interpolate the target value, looping after the exercise duration."""
    t = timestamp_s % exercise.duration_s
    previous = exercise.targets[0]
    for current in exercise.targets[1:]:
        if t <= current.time_s:
            span = current.time_s - previous.time_s
            if span <= 0:
                return current.value
            fraction = (t - previous.time_s) / span
            return previous.value + ((current.value - previous.value) * fraction)
        previous = current
    return exercise.targets[-1].value


def score_exercise_frame(
    exercise: ExerciseDefinition,
    *,
    timestamp_s: float,
    voiced: bool,
    pitch_ambiguous: bool = False,
    f0_hz: float | None = None,
    formant_dispersion_hz: float | None = None,
) -> ExerciseFrameScore:
    """Score one realtime packet against an exercise target."""
    target = target_value_at(exercise, timestamp_s)
    observed = f0_hz if exercise.metric == "pitch_hz" else formant_dispersion_hz
    reasons: list[ExerciseReasonCode] = ["live_preview"]
    if exercise.metric == "formant_dispersion_hz":
        reasons.append("experimental_resonance")
    if not exercise.scoring_enabled:
        reasons.append("uncalibrated_estimator")
        return _unscored(exercise, timestamp_s, target, reasons)
    # Voicing is checked first: a silent frame is "unvoiced" on the wire even
    # while a pitch conflict is unresolved — ambiguity is a statement about a
    # voiced frame's F0, not about silence.
    if exercise.metric == "pitch_hz" and not voiced:
        reasons.append("unvoiced")
        return _unscored(exercise, timestamp_s, target, reasons)
    if exercise.metric == "pitch_hz" and pitch_ambiguous:
        reasons.append("pitch_ambiguous")
        return _unscored(exercise, timestamp_s, target, reasons)
    if observed is None:
        reasons.append("missing_metric")
        return _unscored(exercise, timestamp_s, target, reasons)

    error = observed - target
    abs_error = fabs(error)
    within = abs_error <= exercise.tolerance
    if within:
        reasons.append("target_met")
    elif error < 0:
        reasons.append("below_target")
    else:
        reasons.append("above_target")
    return ExerciseFrameScore(
        exercise_id=exercise.id,
        timestamp_s=timestamp_s,
        metric=exercise.metric,
        target_value=target,
        observed_value=observed,
        error=error,
        within_target=within,
        score=max(0.0, 1.0 - (abs_error / (exercise.tolerance * 2.0))),
        reasons=tuple(reasons),
    )


def summarize_exercise_scores(
    exercise_id: str,
    scores: list[ExerciseFrameScore],
) -> ExerciseSessionSummary:
    scored = [score for score in scores if score.observed_value is not None]
    within = [score for score in scored if score.within_target]
    errors = [fabs(score.error) for score in scored if score.error is not None]
    return ExerciseSessionSummary(
        exercise_id=exercise_id,
        frame_count=len(scores),
        scored_frame_count=len(scored),
        adherence=(len(within) / len(scored)) if scored else 0.0,
        mean_abs_error=(sum(errors) / len(errors)) if errors else None,
    )


def _unscored(
    exercise: ExerciseDefinition,
    timestamp_s: float,
    target: float,
    reasons: list[ExerciseReasonCode],
) -> ExerciseFrameScore:
    return ExerciseFrameScore(
        exercise_id=exercise.id,
        timestamp_s=timestamp_s,
        metric=exercise.metric,
        target_value=target,
        observed_value=None,
        error=None,
        within_target=False,
        score=0.0,
        reasons=tuple(reasons),
    )
