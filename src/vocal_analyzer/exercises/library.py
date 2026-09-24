"""Built-in guided exercise library."""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final

from vocal_analyzer.exercises.models import ExerciseDefinition, ExerciseTargetPoint, StageKind
from vocal_analyzer.exercises.targets import ExerciseTargetProfile, derive_exercise_target_profile
from vocal_analyzer.models.results import AnalysisResult

logger = logging.getLogger(__name__)

EXERCISE_LIBRARY_SCHEMA_VERSION: Final[str] = "exercise-library-v1"
SESSION_PLAN_SCHEMA_VERSION: Final[str] = "session-plan-v1"

# Synthetic cross-estimator calibration: max |live - offline| = 543.7 Hz.
# Round up to 600 Hz for diagnostics only. Such a broad envelope cannot
# justify training success, so the cross-estimator exercise is unscored.
RESONANCE_TARGET_TOLERANCE_HZ: Final[float] = 600.0

# Neutral reference midpoint (formant-dispersion Hz) used ONLY to pick which
# drill a guided plan leans toward — never rendered, never scored, never a
# pass/fail threshold. A recent resonance median below it nudges the plan toward
# a brightness drill; above it the plan leans on the pitch glide. Deliberately
# not a gender threshold: it selects a *suggestion*, and the user can always
# switch to free practice or edit the plan.
BRIGHT_LEAN_REFERENCE_HZ: Final[float] = 1250.0

# Suggested minutes-in-seconds per stage. Distinct from an exercise's per-rep
# ``duration_s``: this is how long the ladder suggests spending on the stage.
_WARMUP_STAGE_S: Final[float] = 120.0
_DRILL_STAGE_S: Final[float] = 180.0
_PHRASE_STAGE_S: Final[float] = 120.0
_CARRYOVER_STAGE_S: Final[float] = 120.0


def build_exercise_library(
    profile: ExerciseTargetProfile,
) -> tuple[ExerciseDefinition, ...]:
    """Return adaptive exercises materialized from a user's own history profile."""
    anchor = profile.pitch_anchor_hz
    low = profile.pitch_low_hz
    high = profile.pitch_high_hz
    mid_high = anchor + ((high - anchor) * 0.6)
    resonance = profile.resonance_anchor_hz
    return (
        ExerciseDefinition(
            id="sovte-warmup",
            title="Warmup — straw hum",
            kind="sovte_warmup",
            metric="pitch_hz",
            stage_kind="warmup",
            duration_s=8.0,
            tolerance=30.0,
            targets=(ExerciseTargetPoint(0.0, anchor), ExerciseTargetPoint(8.0, anchor)),
            summary="Gentle semi-occluded warmup — hum easily, no target to chase.",
            cue="Hum through a straw (or an 'mmm') and feel the buzz on your lips — "
            "easy and forward, like you're about to say 'mm-hm'. No number to hit.",
        ),
        ExerciseDefinition(
            id="constant-pitch",
            title="Constant Pitch",
            kind="constant_pitch",
            metric="pitch_hz",
            duration_s=8.0,
            tolerance=12.0,
            targets=(ExerciseTargetPoint(0.0, anchor), ExerciseTargetPoint(8.0, anchor)),
            summary="Hold a steady pitch near your recent median.",
            cue="Rest the tone on a single, easy note — like holding an 'ah' you could "
            "keep going all afternoon.",
        ),
        ExerciseDefinition(
            id="pitch-glide",
            title="Pitch Glide",
            kind="pitch_glide",
            metric="pitch_hz",
            duration_s=8.0,
            tolerance=18.0,
            targets=(ExerciseTargetPoint(0.0, low), ExerciseTargetPoint(8.0, high)),
            summary="Glide across your recent comfortable pitch span.",
            cue="Let the note float up and over — bright and light, like calling to a "
            "friend across a small room. If it feels effortful, shrink the glide.",
        ),
        ExerciseDefinition(
            id="pitch-stair",
            title="Pitch Stair",
            kind="pitch_stair",
            metric="pitch_hz",
            duration_s=10.0,
            tolerance=16.0,
            targets=(
                ExerciseTargetPoint(0.0, low),
                ExerciseTargetPoint(2.5, anchor),
                ExerciseTargetPoint(5.0, high),
                ExerciseTargetPoint(7.5, anchor),
                ExerciseTargetPoint(10.0, low),
            ),
            summary="Step between low, middle, and high targets.",
            cue="Step up and down like walking a few stairs — settle on each step "
            "before you take the next.",
        ),
        ExerciseDefinition(
            id="chant",
            title="Chant",
            kind="chant",
            metric="pitch_hz",
            duration_s=10.0,
            tolerance=10.0,
            targets=(ExerciseTargetPoint(0.0, anchor), ExerciseTargetPoint(10.0, anchor)),
            summary="Keep the tone narrow around your recent pitch anchor.",
            cue="Chant on one note, like a soft 'na-na-na' — keep it even and unhurried.",
        ),
        ExerciseDefinition(
            id="intonation-arc",
            title="Intonation Arc",
            kind="intonation",
            metric="pitch_hz",
            duration_s=9.0,
            tolerance=16.0,
            targets=(
                ExerciseTargetPoint(0.0, anchor),
                ExerciseTargetPoint(3.0, mid_high),
                ExerciseTargetPoint(6.0, anchor),
                ExerciseTargetPoint(9.0, high),
            ),
            summary="Practice a small phrase-like pitch arc.",
            cue="Ride the little rise and fall of a friendly question — lift toward the "
            "end like you mean 'right?'.",
        ),
        ExerciseDefinition(
            id="resonance-target",
            title="Resonance Target",
            kind="resonance_target",
            metric="formant_dispersion_hz",
            duration_s=10.0,
            tolerance=RESONANCE_TARGET_TOLERANCE_HZ,
            scoring_enabled=False,
            targets=(
                ExerciseTargetPoint(0.0, resonance),
                ExerciseTargetPoint(10.0, resonance),
            ),
            summary="Explore live F1-F3 spacing without a score; "
            "offline baselines are not calibrated.",
            cue="Keep the sound bright and forward — imagine the tone landing behind "
            "your top teeth, in a smaller, sunnier space.",
        ),
        ExerciseDefinition(
            id="phrase-read",
            title="Phrase — read a line",
            kind="phrase_read",
            metric="pitch_hz",
            stage_kind="phrase",
            duration_s=9.0,
            tolerance=18.0,
            targets=(
                ExerciseTargetPoint(0.0, anchor),
                ExerciseTargetPoint(3.0, mid_high),
                ExerciseTargetPoint(6.0, anchor),
                ExerciseTargetPoint(9.0, high),
            ),
            summary="Read a short line aloud, keeping the same brightness you built.",
            cue="Read it the way you'd tell a friend some good news — natural rhythm, "
            "the brightness riding along underneath the words.",
        ),
        ExerciseDefinition(
            id="carryover-prompt",
            title="Carryover — say it like you'd say it",
            kind="carryover_prompt",
            metric="pitch_hz",
            stage_kind="carryover",
            duration_s=8.0,
            tolerance=24.0,
            targets=(ExerciseTargetPoint(0.0, anchor), ExerciseTargetPoint(8.0, anchor)),
            summary="Speak spontaneously — no gauges, just your ear. Reviewed after.",
            cue="Answer out loud, like a real conversation: what did you have for "
            "breakfast? Let the voice you've been building just show up on its own.",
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
    """An ordered warmup → drill → phrase → carryover ladder for today.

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
) -> SessionPlan:
    """Derive today's guided ladder from the user's history profile.

    Deterministic: the lean (which drill to feature) is a pure function of the
    profile's resonance anchor, so identical history yields an identical plan.
    The lean only *selects a suggestion* — it is never a score or a verdict.
    """
    by_id = {exercise.id: exercise for exercise in exercises}
    # A recent resonance median below the neutral reference leans the plan
    # toward a brightness drill; otherwise it leans on the pitch glide.
    leans_bright = profile.resonance_anchor_hz < BRIGHT_LEAN_REFERENCE_HZ
    drill_id = "resonance-target" if leans_bright else "pitch-glide"

    stage_specs = (
        ("sovte-warmup", _WARMUP_STAGE_S),
        (drill_id, _DRILL_STAGE_S),
        ("phrase-read", _PHRASE_STAGE_S),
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

    if leans_bright:
        title = "Bright & steady"
        rationale = (
            "Built from your recent practice — resonance has been running on the "
            "darker side, so today leans brighter."
            if profile.history_count
            else "A brightness-leaning starter ladder — it will adapt as you log practice."
        )
    else:
        title = "Balanced & steady"
        rationale = (
            "Built from your recent practice — pitch and resonance are tracking "
            "together, so today keeps the two balanced."
            if profile.history_count
            else "A balanced starter ladder — it will adapt as you log practice."
        )
    plan_id = "guided-bright" if leans_bright else "guided-balanced"
    return SessionPlan(plan_id=plan_id, title=title, rationale=rationale, stages=tuple(stages))


def present_exercise_library(results: Iterable[AnalysisResult]) -> dict[str, object]:
    """Materialize the public exercise library from explicit saved analysis history."""
    profile = derive_exercise_target_profile(results)
    exercises = build_exercise_library(profile)
    return {
        "schema_version": EXERCISE_LIBRARY_SCHEMA_VERSION,
        "profile": profile.to_dict(),
        "items": [exercise.to_dict() for exercise in exercises],
        "session_plan": build_session_plan(profile, exercises).to_dict(),
    }
