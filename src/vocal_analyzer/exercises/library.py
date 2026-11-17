"""Built-in guided exercise library."""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass
from functools import partial
from typing import Final, Literal, TypeAlias

from vocal_analyzer.exercises.models import ExerciseDefinition, ExerciseTargetPoint, StageKind
from vocal_analyzer.exercises.targets import ExerciseTargetProfile, derive_exercise_target_profile
from vocal_analyzer.exercises.vowel_chains import VOWEL_CHAINS
from vocal_analyzer.models.profiles import PITCH_METRIC, RESONANCE_METRIC, VoiceGoalProfile
from vocal_analyzer.models.results import AnalysisResult

logger = logging.getLogger(__name__)

EXERCISE_LIBRARY_SCHEMA_VERSION: Final[str] = "exercise-library-v1"
SESSION_PLAN_SCHEMA_VERSION: Final[str] = "session-plan-v1"

# Frame-to-frame spread of the live estimator (live_lpc_f1_f3_v1): the 90th
# percentile of |packet dispersion - take median| over 20 ms packets, measured by
# tests/test_realtime/test_resonance.py. Ten synthetic harmonic vowels: 103.8 Hz;
# 27 klattwerk vowels (F0 110-220 Hz, dispersion 950-1150 Hz, /a i u/): 117.2 Hz.
# Rounded up to the next 10 Hz.
LIVE_RESONANCE_TOLERANCE_HZ: Final[float] = 120.0

# Which way the user's goal asks a lever to move: toward a higher band, toward
# a lower band, or nowhere (tracking only, or already inside a centered band).
Direction: TypeAlias = Literal["raise", "lower", "neutral"]

# Suggested minutes-in-seconds per stage. Distinct from an exercise's per-rep
# ``duration_s``: this is how long the ladder suggests spending on the stage.
_WARMUP_STAGE_S: Final[float] = 120.0
_DRILL_STAGE_S: Final[float] = 180.0
_CARRYOVER_STAGE_S: Final[float] = 120.0

# Exercises defined below that the picker and the guided ladder leave out until they can do
# what they say: "phrase-read" asks for a line to read and supplies none (#923).
_NOT_OFFERED: Final[frozenset[str]] = frozenset({"phrase-read"})


_PITCH_GLIDE_CUES: Final[dict[Direction, str]] = {
    "raise": "Glide up lightly, as if calling to a friend across a small room. If it takes "
    "effort, make the glide smaller.",
    "lower": "Glide down and let the note settle, like a relaxed 'hmm'. If it takes effort, "
    "make the glide smaller.",
    "neutral": "Glide evenly across your easy range. If it takes effort, make the glide smaller.",
}
_RESONANCE_TARGET_CUES: Final[dict[Direction, str]] = {
    "raise": "Keep the sound bright and forward, as if the tone lands behind your top teeth.",
    "lower": "Let the sound open and settle back, as if it fills the space behind your tongue.",
    "neutral": "Try a brighter vowel, then a darker one, and listen to the difference.",
}
_PHRASE_READ_CUES: Final[dict[Direction, str]] = {
    "raise": "Read it as you would tell a friend good news, keeping the sound bright.",
    "lower": "Read it as you would tell a friend good news, keeping the sound warm.",
    "neutral": "Read it as you would tell a friend good news.",
}


def _lever_direction(
    goal: VoiceGoalProfile, metric: str, anchor_hz: float, *, has_history: bool
) -> Direction:
    """Return which way ``goal`` asks the ``metric`` lever to move from ``anchor_hz``.

    A centered goal (androgynous) has no fixed direction, so it follows the user's
    recorded anchor; with no history the anchor is a default, not the user, so the
    direction stays neutral.
    """
    target = goal.target_directions.get(metric)
    if target == "up":
        return "raise"
    if target == "down":
        return "lower"
    if target == "center" and has_history:
        state = goal.target_state(metric, anchor_hz)
        if state == "below":
            return "raise"
        if state == "above":
            return "lower"
    return "neutral"


def _band_gap(goal: VoiceGoalProfile, metric: str, anchor_hz: float) -> float:
    """Distance from ``anchor_hz`` to the goal band, as a fraction of the nearer edge."""
    band = goal.target_bands.get(metric)
    if band is None:
        return 0.0
    if anchor_hz < band.low:
        return (band.low - anchor_hz) / band.low
    if anchor_hz > band.high:
        return (anchor_hz - band.high) / band.high
    return 0.0


def build_exercise_library(
    profile: ExerciseTargetProfile,
    goal: VoiceGoalProfile,
) -> tuple[ExerciseDefinition, ...]:
    """Return adaptive exercises materialized from a user's own history profile.

    Targets come from the user's history; the cue wording (and the glide's
    direction) follows which way ``goal`` asks each lever to move.
    """
    has_history = profile.history_count > 0
    pitch_direction = _lever_direction(
        goal, PITCH_METRIC, profile.pitch_anchor_hz, has_history=has_history
    )
    resonance_direction = _lever_direction(
        goal, RESONANCE_METRIC, profile.resonance_anchor_hz, has_history=has_history
    )
    anchor = profile.pitch_anchor_hz
    low = profile.pitch_low_hz
    high = profile.pitch_high_hz
    mid_high = anchor + ((high - anchor) * 0.6)
    resonance = profile.resonance_anchor_hz
    # Every pitch exercise is scored in cents, the same musical distance at any pitch.
    pitch_exercise = partial(ExerciseDefinition, metric="pitch_hz", tolerance_unit="cents")
    return (
        pitch_exercise(
            id="sovte-warmup",
            title="Warmup, straw hum",
            kind="sovte_warmup",
            stage_kind="warmup",
            duration_s=8.0,
            tolerance=290.0,
            targets=(ExerciseTargetPoint(0.0, anchor), ExerciseTargetPoint(8.0, anchor)),
            summary="An easy hum to start.",
            cue="Hum through a straw, or on 'mmm', and feel the buzz on your lips. Keep it easy.",
        ),
        pitch_exercise(
            id="constant-pitch",
            title="Constant pitch",
            kind="constant_pitch",
            duration_s=8.0,
            tolerance=115.0,
            targets=(ExerciseTargetPoint(0.0, anchor), ExerciseTargetPoint(8.0, anchor)),
            summary="Hold a steady pitch near your recent median.",
            cue="Hold one easy note on 'ah', at an effort you could keep up.",
        ),
        pitch_exercise(
            id="pitch-glide",
            title="Pitch glide",
            kind="pitch_glide",
            duration_s=8.0,
            tolerance=175.0,
            targets=(
                (ExerciseTargetPoint(0.0, high), ExerciseTargetPoint(8.0, low))
                if pitch_direction == "lower"
                else (ExerciseTargetPoint(0.0, low), ExerciseTargetPoint(8.0, high))
            ),
            summary="Glide across your recent comfortable pitch range.",
            cue=_PITCH_GLIDE_CUES[pitch_direction],
        ),
        pitch_exercise(
            id="pitch-stair",
            title="Pitch stair",
            kind="pitch_stair",
            duration_s=10.0,
            tolerance=155.0,
            targets=(
                ExerciseTargetPoint(0.0, low),
                ExerciseTargetPoint(2.5, anchor),
                ExerciseTargetPoint(5.0, high),
                ExerciseTargetPoint(7.5, anchor),
                ExerciseTargetPoint(10.0, low),
            ),
            summary="Step between low, middle and high targets.",
            cue="Step up and down as on stairs. Settle on each note before the next.",
        ),
        pitch_exercise(
            id="chant",
            title="Chant",
            kind="chant",
            duration_s=10.0,
            tolerance=95.0,
            targets=(ExerciseTargetPoint(0.0, anchor), ExerciseTargetPoint(10.0, anchor)),
            summary="Chant on one note, close to your recent pitch.",
            cue="Chant 'na-na-na' softly and evenly.",
        ),
        pitch_exercise(
            id="intonation-arc",
            title="Intonation arc",
            kind="intonation",
            duration_s=9.0,
            tolerance=155.0,
            targets=(
                ExerciseTargetPoint(0.0, anchor),
                ExerciseTargetPoint(3.0, mid_high),
                ExerciseTargetPoint(6.0, anchor),
                ExerciseTargetPoint(9.0, high),
            ),
            summary="Follow a small rise and fall, as in a question.",
            cue="Rise toward the end, as when you ask 'right?'.",
        ),
        ExerciseDefinition(
            id="resonance-target",
            title="Resonance target",
            kind="resonance_target",
            metric="formant_dispersion_hz",
            duration_s=10.0,
            tolerance=LIVE_RESONANCE_TOLERANCE_HZ,
            scoring_enabled=False,
            targets=(
                ExerciseTargetPoint(0.0, resonance),
                ExerciseTargetPoint(10.0, resonance),
            ),
            summary="Watch your live resonance move. It is not scored.",
            cue=_RESONANCE_TARGET_CUES[resonance_direction],
            sequences=VOWEL_CHAINS,
        ),
        pitch_exercise(
            id="phrase-read",
            title="Phrase, read a line",
            kind="phrase_read",
            stage_kind="phrase",
            duration_s=9.0,
            tolerance=175.0,
            targets=(
                ExerciseTargetPoint(0.0, anchor),
                ExerciseTargetPoint(3.0, mid_high),
                ExerciseTargetPoint(6.0, anchor),
                ExerciseTargetPoint(9.0, high),
            ),
            summary="Read a short line aloud in the voice from the drill.",
            cue=_PHRASE_READ_CUES[resonance_direction],
        ),
        pitch_exercise(
            id="carryover-prompt",
            title="Carryover, say it like you'd say it",
            kind="carryover_prompt",
            stage_kind="carryover",
            duration_s=8.0,
            tolerance=230.0,
            targets=(ExerciseTargetPoint(0.0, anchor), ExerciseTargetPoint(8.0, anchor)),
            summary="Speak freely with the gauges hidden.",
            cue="Answer out loud as you would in conversation: what did you have for breakfast?",
        ),
    )


@dataclass(frozen=True)
class SessionStage:
    """One rung of a guided session ladder: an exercise plus a suggested dwell."""

    exercise_id: str
    stage_kind: StageKind
    title: str
    duration_s: float

    def to_dict(self) -> dict[str, object]:
        return {
            "exercise_id": self.exercise_id,
            "stage_kind": self.stage_kind,
            "title": self.title,
            "duration_s": self.duration_s,
        }


@dataclass(frozen=True)
class SessionPlan:
    """An ordered warmup → drill → carryover ladder for today.

    Deterministic given the same history profile: the same anchors always
    produce the same ``plan_id`` and stage order. (The profile itself can move
    as new analyses land, so mid-session stability comes from the client
    fetching the plan once per visit, not from this function alone.)
    """

    plan_id: str
    title: str
    rationale: str
    stages: tuple[SessionStage, ...]
    schema_version: str = SESSION_PLAN_SCHEMA_VERSION

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "plan_id": self.plan_id,
            "title": self.title,
            "rationale": self.rationale,
            "stages": [stage.to_dict() for stage in self.stages],
        }


def build_session_plan(
    profile: ExerciseTargetProfile,
    exercises: tuple[ExerciseDefinition, ...],
    goal: VoiceGoalProfile,
) -> SessionPlan:
    """Derive today's guided ladder from the user's history and goal profile.

    Deterministic: the featured drill is the lever whose recent anchor sits
    furthest outside the goal's band, so identical history and goal yield an
    identical plan. With no history the drill is the scored pitch glide, since
    the anchors are defaults rather than the user's voice. The choice only
    *selects a suggestion* — it is never a score or a verdict.
    """
    by_id = {exercise.id: exercise for exercise in exercises}
    has_history = profile.history_count > 0
    resonance_gap = _band_gap(goal, RESONANCE_METRIC, profile.resonance_anchor_hz)
    pitch_gap = _band_gap(goal, PITCH_METRIC, profile.pitch_anchor_hz)
    if has_history and resonance_gap > pitch_gap:
        lever, anchor_hz, drill_id = (
            RESONANCE_METRIC,
            profile.resonance_anchor_hz,
            "resonance-target",
        )
    else:
        lever, anchor_hz, drill_id = PITCH_METRIC, profile.pitch_anchor_hz, "pitch-glide"
    direction = _lever_direction(goal, lever, anchor_hz, has_history=has_history)

    stage_specs = (
        ("sovte-warmup", _WARMUP_STAGE_S),
        (drill_id, _DRILL_STAGE_S),
        ("carryover-prompt", _CARRYOVER_STAGE_S),
    )
    stages: list[SessionStage] = []
    for exercise_id, duration_s in stage_specs:
        exercise = by_id.get(exercise_id)
        if exercise is None:
            # The stage ids and the library are authored in this module, so a
            # miss is a programmer error (a renamed exercise id). Degrade to a
            # shorter ladder rather than 500ing the exercises endpoint, but say
            # so loudly — two silent tolerances (this and the client's
            # normalizePlan) would otherwise stack into an invisibly vanished
            # feature.
            logger.error("Session-plan stage %r is not in the exercise library.", exercise_id)
            continue
        stages.append(
            SessionStage(
                exercise_id=exercise.id,
                stage_kind=exercise.stage_kind,
                title=exercise.title,
                duration_s=duration_s,
            )
        )

    plan_id, title, rationale = _plan_story(lever, direction, has_history=has_history)
    return SessionPlan(plan_id=plan_id, title=title, rationale=rationale, stages=tuple(stages))


def _plan_story(lever: str, direction: Direction, *, has_history: bool) -> tuple[str, str, str]:
    """Return the plan id, title and rationale for the featured lever and direction."""
    if direction == "neutral":
        return (
            "guided-balanced",
            "Balanced",
            "From your recent practice. Today has no direction for pitch or resonance."
            if has_history
            else "A starter session. It changes as you save takes.",
        )
    if lever == RESONANCE_METRIC:
        plan_id, title, aim = (
            ("guided-bright", "Brighter resonance", "a brighter sound")
            if direction == "raise"
            else ("guided-warm", "Darker resonance", "a darker sound")
        )
        return (
            plan_id,
            title,
            "Resonance is farthest from your band in your recent practice, so today "
            f"works on {aim}.",
        )
    plan_id, title, aim = (
        ("guided-lift", "Higher pitch", "raising pitch")
        if direction == "raise"
        else ("guided-settle", "Lower pitch", "lowering pitch")
    )
    return (
        plan_id,
        title,
        f"Pitch is farthest from your band in your recent practice, so today works on {aim}."
        if has_history
        else f"A starter session that works on {aim} toward your band. It changes as you "
        "save takes.",
    )


def offered_exercises(
    exercises: tuple[ExerciseDefinition, ...],
) -> tuple[ExerciseDefinition, ...]:
    """Return the exercises the picker and the guided ladder offer, in library order."""
    return tuple(exercise for exercise in exercises if exercise.id not in _NOT_OFFERED)


def present_exercise_library(
    results: Iterable[AnalysisResult],
    goal: VoiceGoalProfile,
    *,
    pitch_anchor_hz: float | None = None,
) -> dict[str, object]:
    """Materialize the public exercise library from saved history, the goal profile and the
    saved practice anchor (``target_overrides.pitch.anchor``)."""
    profile = derive_exercise_target_profile(results, saved_pitch_anchor_hz=pitch_anchor_hz)
    exercises = offered_exercises(build_exercise_library(profile, goal))
    return {
        "schema_version": EXERCISE_LIBRARY_SCHEMA_VERSION,
        "profile": profile.to_dict(),
        "items": [exercise.to_dict() for exercise in exercises],
        "session_plan": build_session_plan(profile, exercises, goal).to_dict(),
    }
