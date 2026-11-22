"""Realtime exercise scoring helpers."""

from __future__ import annotations

from math import fabs, isfinite, log2

from vocal_analyzer.exercises.models import (
    UNSCORED_REASONS,
    ExerciseDefinition,
    ExerciseFrameScore,
    ExerciseReasonCode,
)


def target_value_at(exercise: ExerciseDefinition, timestamp_s: float) -> float | None:
    """Interpolate the target value, looping after the exercise duration.

    None for an exercise that prescribes no value (an unscored one may have no targets).
    """
    if not exercise.targets:
        return None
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
    # A scored exercise always has targets (ExerciseDefinition), so `target` is None only unscored.
    if not exercise.scoring_enabled or target is None:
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
    if observed is None or (
        exercise.tolerance_unit == "cents" and not (isfinite(observed) and observed > 0)
    ):
        reasons.append("missing_metric")
        return _unscored(exercise, timestamp_s, target, reasons)
    if (reason := UNSCORED_REASONS.get(exercise.separation_policy or "")) is not None:
        # The observed value stays so the live trace still draws; no verdict.
        return ExerciseFrameScore(
            exercise_id=exercise.id,
            timestamp_s=timestamp_s,
            metric=exercise.metric,
            target_value=target,
            observed_value=observed,
            error=None,
            within_target=False,
            score=0.0,
            reasons=tuple(reasons),
            error_unit=exercise.tolerance_unit,
            reason=reason,
        )

    error = (
        1200.0 * log2(observed / target)
        if exercise.tolerance_unit == "cents"
        else observed - target
    )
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
        error_unit=exercise.tolerance_unit,
    )


def _unscored(
    exercise: ExerciseDefinition,
    timestamp_s: float,
    target: float | None,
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
        error_unit=exercise.tolerance_unit,
    )
