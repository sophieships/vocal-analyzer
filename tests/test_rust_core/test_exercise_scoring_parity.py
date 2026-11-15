"""The Rust exercise scorer reproduces ``exercises/scoring.py`` on every call the analyzer makes.

The replay set carries no exercise, so the definitions come from the repo's own catalog,
``build_exercise_library`` on the profile ``tests/test_realtime/test_analyzer.py`` uses
(150/180/220 Hz, resonance anchor 1120 Hz), plus the narrow profile of
``tests/test_exercises/test_separation_policy.py`` (168/180/192 Hz):

- ``constant-pitch`` and ``chant`` (cents, no separation policy);
- ``pitch-stair`` (cents, ``scored``) and the narrow ``pitch-glide``
  (``unscored-narrow-span``), ``phrase-read`` (``band-only``);
- ``resonance-target`` as shipped (``scoring_enabled=False``) and with scoring enabled
  (``formant_dispersion_hz`` in Hz);
- ``intonation-arc`` squeezed to 1 s, so its target loops several times in each stream.

The reference ``StreamingAnalyzer`` runs each definition (``RealtimeConfig(exercise=...)``,
levels, pitch and resonance enabled) over the 40 replay streams and the 8 octave-scenario
streams; every ``score_exercise_frame`` call is recorded with its arguments and result
and repeated through the binding, comparing every ``ExerciseFrameScore`` field.

Exact by construction: the branch taken before the error (scoring disabled, voicing,
pitch ambiguity, missing metric) reads the same flags and values; ``target_value_at`` is
Python's float ``%`` (the remainder takes the divisor's sign; the analyzer's timestamps
are non-negative) and a linear interpolation in the same order; an error in Hz is one
subtraction. So ``target_value``, ``observed_value``, ``reason`` and, in Hz, ``error``,
``within_target``, ``score`` and ``reasons`` are exact.

To rounding: in cents, ``error = 1200 * log2(observed / target)``; ``math.log2`` is the
platform's (taken as within 2 ulp) and ``libm::log2`` within 1 ulp, plus the product's
rounding on each side, so tau = 8u |error|. ``score = max(0, 1 - |error| / (2 tol))``
differs by tau / (2 tol) + 4u. Ties, on the reference's error: ``within_target``
(``|error| <= tolerance``) when ||error| - tolerance| <= tau; a tie lets
``within_target``, the last reason and ``score`` differ. Below versus above target is
decided only outside the tolerance, where |error| > tolerance > tau, so it cannot tie.
``separation_policy`` compares ``high * 2**(-tol/1200)`` with ``low * 2**(tol/1200)``;
Python's ``**`` is the platform's ``pow`` and the port's is ``libm::pow``, each within
1 ulp, so a tie is |top - bottom| <= 4u (top + bottom).

Measured on macOS arm64: 24,736 calls (8 definitions, 3,092 packets each over 48
streams); 1,072 past the looping definition's duration. Branches per pitch definition:
983 ``unvoiced``, 94 ``pitch_ambiguous`` (the octave scenarios), 2,015 reaching the
policy; the disabled resonance definition 3,092 ``uncalibrated_estimator``; the scored
one 586 ``missing_metric`` and 2,506 verdicts in Hz, all exact. Cents verdicts: 8,060
(2,777 ``target_met``, 540 ``below_target``, 4,743 ``above_target``); ``error`` differs
on 107, by at most 2.3e-13 cents, 43% of tau; ``score`` on 27, by at most 3.3e-16, 25%
of its bound. 0 ties on ``within_target`` (the closest error is 0.064 cents from its
tolerance); 8 errors are exactly 0 (observed equals target), where both ``log2`` return
0. Separation margins |top - bottom|: 37.1 Hz (``scored``), 12.3 Hz
(``unscored-narrow-span``) and 4.3 Hz (the looping arc, ``scored``); 0 ties.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, replace
from functools import cache
from typing import Any

import pytest
import vocal_analyzer_core

from tests.test_rust_core.analyzer_calls import octave_streams
from tests.test_rust_core.foundation_frames import chunk_timestamps, streams
from vocal_analyzer.exercises import scoring
from vocal_analyzer.exercises.library import build_exercise_library
from vocal_analyzer.exercises.models import (
    MOVING_PITCH_KINDS,
    ExerciseDefinition,
    ExerciseFrameScore,
)
from vocal_analyzer.exercises.targets import ExerciseTargetProfile
from vocal_analyzer.models.profiles import FEMININE_REFERENCE
from vocal_analyzer.realtime import analyzer
from vocal_analyzer.realtime.models import RealtimeConfig

U = 2.0**-53
EXACT_FIELDS = (
    "schema_version",
    "exercise_id",
    "timestamp_s",
    "metric",
    "target_value",
    "observed_value",
    "error_unit",
    "reason",
)


def _library(low: float, anchor: float, high: float) -> dict[str, ExerciseDefinition]:
    profile = ExerciseTargetProfile(
        pitch_anchor_hz=anchor,
        pitch_low_hz=low,
        pitch_high_hz=high,
        resonance_anchor_hz=1120.0,
        history_count=2,
    )
    return {item.id: item for item in build_exercise_library(profile, FEMININE_REFERENCE)}


def _looping(exercise: ExerciseDefinition, duration_s: float) -> ExerciseDefinition:
    scale = duration_s / exercise.duration_s
    targets = tuple(replace(point, time_s=point.time_s * scale) for point in exercise.targets)
    return replace(exercise, id=f"{exercise.id}-looping", duration_s=duration_s, targets=targets)


@cache
def exercises() -> tuple[ExerciseDefinition, ...]:
    library = _library(150.0, 180.0, 220.0)
    resonance = library["resonance-target"]
    return (
        library["constant-pitch"],
        library["chant"],
        library["pitch-stair"],
        _library(168.0, 180.0, 192.0)["pitch-glide"],
        library["phrase-read"],
        resonance,
        replace(resonance, id="resonance-target-scored", scoring_enabled=True),
        _looping(library["intonation-arc"], 1.0),
    )


@dataclass(frozen=True)
class ScoreCall:
    stream: str
    exercise: ExerciseDefinition
    kwargs: dict[str, Any]
    expected: ExerciseFrameScore


@cache
def recorded_calls() -> tuple[ScoreCall, ...]:
    calls: list[ScoreCall] = []
    for exercise in exercises():
        for stream in [*streams(), *octave_streams()]:

            def score_exercise_frame(
                definition: ExerciseDefinition, *, _stream: str = stream.name, **kwargs: Any
            ) -> ExerciseFrameScore:
                expected = scoring.score_exercise_frame(definition, **kwargs)
                calls.append(ScoreCall(_stream, definition, kwargs, expected))
                return expected

            with pytest.MonkeyPatch.context() as patch:
                patch.setattr(analyzer, "score_exercise_frame", score_exercise_frame)
                config = RealtimeConfig(
                    sample_rate_hz=stream.sample_rate_hz,
                    enabled_metrics=("levels", "pitch", "resonance"),
                    exercise=exercise,
                )
                live = analyzer.StreamingAnalyzer(config)
                for chunk, timestamp_s in zip(
                    stream.chunks(), chunk_timestamps(stream), strict=True
                ):
                    live.accept_samples(
                        chunk, sample_rate_hz=stream.sample_rate_hz, timestamp_s=timestamp_s
                    )
    return tuple(calls)


@dataclass(frozen=True)
class ScoreTrace:
    tolerance: float
    ties: frozenset[str]


def _trace(exercise: ExerciseDefinition, expected: ExerciseFrameScore) -> ScoreTrace:
    """The reference error's tolerance and the decisions it ties."""
    if expected.error is None or exercise.tolerance_unit == "hz":
        return ScoreTrace(0.0, frozenset())
    tolerance = 8 * U * abs(expected.error)
    within_tie = abs(abs(expected.error) - exercise.tolerance) <= tolerance
    return ScoreTrace(tolerance, frozenset({"within_target"} if within_tie else ()))


def _separation_tie(exercise: ExerciseDefinition) -> bool:
    values = [point.value for point in exercise.targets]
    if exercise.kind not in MOVING_PITCH_KINDS or exercise.tolerance_unit != "cents":
        return False
    top = max(values) * 2 ** (-exercise.tolerance / 1200)
    bottom = min(values) * 2 ** (exercise.tolerance / 1200)
    return abs(top - bottom) <= 4 * U * (top + bottom)


def _assert_score_matches(exercise: ExerciseDefinition, expected: Any, actual: Any) -> None:
    context = (exercise.id, expected)
    for name in EXACT_FIELDS:
        assert getattr(actual, name) == getattr(expected, name), (name, context)
    trace = _trace(exercise, expected)
    if expected.error is None:
        assert actual.error is None, context
    else:
        assert abs(actual.error - expected.error) <= trace.tolerance, context
    assert actual.reasons[:-1] == list(expected.reasons[:-1]), context
    if "within_target" in trace.ties:
        return
    assert actual.within_target == expected.within_target, context
    assert actual.reasons[-1] == expected.reasons[-1], context
    if trace.tolerance == 0.0:
        assert actual.score == expected.score, context
    else:
        assert (
            abs(actual.score - expected.score) <= trace.tolerance / (2 * exercise.tolerance) + 4 * U
        ), context


def test_the_definitions_cover_every_policy_and_both_metrics() -> None:
    definitions = exercises()
    assert {item.separation_policy for item in definitions} == {
        None,
        "scored",
        "unscored-narrow-span",
        "band-only",
    }
    assert {(item.metric, item.tolerance_unit) for item in definitions} == {
        ("pitch_hz", "cents"),
        ("formant_dispersion_hz", "hz"),
    }
    assert {item.scoring_enabled for item in definitions} == {True, False}
    assert not any(_separation_tie(item) for item in definitions)


def test_scores_match_every_call_the_analyzer_makes() -> None:
    calls = recorded_calls()
    reasons: Counter[str] = Counter()
    loops = 0
    for call in calls:
        actual = vocal_analyzer_core.score_exercise_frame(call.exercise, **call.kwargs)
        _assert_score_matches(call.exercise, call.expected, actual)
        reasons.update(call.expected.reasons)
        reasons[f"reason: {call.expected.reason}"] += 1
        loops += call.kwargs["timestamp_s"] >= call.exercise.duration_s
    assert loops > 0
    assert {
        "target_met",
        "below_target",
        "above_target",
        "unvoiced",
        "pitch_ambiguous",
        "missing_metric",
        "experimental_resonance",
        "uncalibrated_estimator",
        "reason: steps too close to score",
        "reason: scored on the target band",
    } <= set(reasons), reasons


def test_target_value_matches_on_every_recorded_timestamp() -> None:
    for call in recorded_calls():
        timestamp_s = call.kwargs["timestamp_s"]
        expected = scoring.target_value_at(call.exercise, timestamp_s)
        assert vocal_analyzer_core.target_value_at(call.exercise, timestamp_s) == expected


@pytest.mark.parametrize("timestamp_s", [0.0, 0.25, 1.0, 2.0, 3.0000000000000004, 1e6 + 0.5])
@pytest.mark.parametrize("exercise", exercises(), ids=lambda item: item.id)
def test_target_value_matches_at_the_loop_seams(
    exercise: ExerciseDefinition, timestamp_s: float
) -> None:
    expected = scoring.target_value_at(exercise, timestamp_s)
    assert vocal_analyzer_core.target_value_at(exercise, timestamp_s) == expected


EDGE_FRAMES = {
    "unvoiced while ambiguous": {"voiced": False, "pitch_ambiguous": True, "f0_hz": 180.0},
    "ambiguous": {"voiced": True, "pitch_ambiguous": True, "f0_hz": 180.0},
    "voiced without F0": {"voiced": True},
    "NaN F0": {"voiced": True, "f0_hz": math.nan},
    "zero F0": {"voiced": True, "f0_hz": 0.0},
    "on target": {"voiced": True, "f0_hz": 180.0, "formant_dispersion_hz": 1120.0},
    "at the Hz tolerance": {"voiced": True, "f0_hz": 180.0, "formant_dispersion_hz": 1240.0},
    "an octave low": {"voiced": True, "f0_hz": 90.0, "formant_dispersion_hz": 400.0},
    "an octave high": {"voiced": False, "f0_hz": 360.0, "formant_dispersion_hz": 2000.0},
}


@pytest.mark.parametrize("frame", EDGE_FRAMES.values(), ids=EDGE_FRAMES.keys())
@pytest.mark.parametrize("exercise", exercises(), ids=lambda item: item.id)
def test_edge_frames_match_the_reference(
    exercise: ExerciseDefinition, frame: dict[str, Any]
) -> None:
    kwargs = {"timestamp_s": 0.5, **frame}
    expected = scoring.score_exercise_frame(exercise, **kwargs)
    actual = vocal_analyzer_core.score_exercise_frame(exercise, **kwargs)
    _assert_score_matches(exercise, expected, actual)
