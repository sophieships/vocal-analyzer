"""The frozen decision rules of RULES.md, as one function without audio or files.

Change nothing here after a session has been recorded. A new rule needs a new session.
Version 2 followed an attack on version 1 with simulated sessions. Each change makes a PASS harder.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from math import comb
from statistics import median

from benchmarks.experiments.microphone_session.cards import CONTRAST, CONTROLS

RULES_VERSION = 2
KINDS = (CONTRAST, *CONTROLS)
READINGS = ("gauge", "narrow", "scale")
FAKES = ("treble", "pitch", "loudness", "random")

CHANCE = 0.05
GOOD_METER = 0.9
MIN_CONTRAST_PAIRS = 6
MIN_CONTROL_PAIRS = 2
QUIET_SHARE = 0.5
MIN_PITCH_STEP_ST = 2.0


@dataclass(frozen=True)
class Pair:
    """The changed reading minus the plain one, per meter. ``None`` is a missing number.

    Hz and scale shifts are natural-log ratios, level shifts are decibels. ``heard`` is the
    blind listener's answer: whether the intended change was audible, or ``None`` before
    the listening step.
    """

    pair: str
    kind: str
    shifts: Mapping[str, float | None]
    pitch_st: float
    heard: bool | None = None


@dataclass(frozen=True)
class Verdict:
    meter: str
    verdict: str
    reason: str
    pairs: int = 0
    correct: int = 0
    shift: float | None = None
    controls: dict[str, float] = field(default_factory=dict)


def _tail(correct: int, pairs: int, chance: float) -> float:
    """Probability of at least ``correct`` right answers."""
    return sum(
        comb(pairs, k) * chance**k * (1 - chance) ** (pairs - k) for k in range(correct, pairs + 1)
    )


def judge_meter(meter: str, pairs: Sequence[Pair]) -> Verdict:
    """PASS, FAIL or CANNOT TELL for one meter, from the pairs that remain in the session."""

    def shifts(kind: str) -> list[float]:
        return [
            value
            for pair in pairs
            if pair.kind == kind and (value := pair.shifts.get(meter)) is not None
        ]

    contrast = shifts(CONTRAST)
    if len(contrast) < MIN_CONTRAST_PAIRS:
        return Verdict(
            meter, "CANNOT TELL", "too few brightness pairs with a number", len(contrast)
        )
    count, correct, shift = len(contrast), sum(s > 0 for s in contrast), median(contrast)
    controls = {kind: [abs(s) for s in shifts(kind)] for kind in CONTROLS}
    sizes = {kind: median(values) for kind, values in controls.items() if values}

    def result(verdict: str, reason: str) -> Verdict:
        return Verdict(meter, verdict, reason, count, correct, shift, sizes)

    if 1 - _tail(correct + 1, count, GOOD_METER) <= CHANCE:
        return result("FAIL", "it often missed the direction of the brightness change")
    enough = [kind for kind in CONTROLS if len(controls[kind]) >= MIN_CONTROL_PAIRS]
    fooled = [kind for kind in enough if sizes[kind] >= shift]
    if fooled:
        return result("FAIL", f"it moved as much for {' and '.join(fooled)} as for brightness")
    if len(enough) < len(CONTROLS):
        return result("CANNOT TELL", "too few control pairs with a number")
    if _tail(correct, count, 0.5) > CHANCE:
        return result("CANNOT TELL", "too few brightness pairs in the right direction")
    loud = [kind for kind in CONTROLS if sizes[kind] > QUIET_SHARE * shift]
    if loud:
        return result("CANNOT TELL", f"it moved more than half as much for {' and '.join(loud)}")
    wild = [kind for kind in CONTROLS if max(controls[kind]) >= shift]
    if wild:
        names = " and ".join(wild)
        return result("CANNOT TELL", f"one {names} pair moved as much as a brightness change")
    return result("PASS", "it followed brightness and moved at most half as much otherwise")


def session_problem(pairs: Sequence[Pair], fakes: Sequence[Verdict]) -> str | None:
    """Why this session cannot approve any reading, or ``None``."""
    steps = {kind: [pair.pitch_st for pair in pairs if pair.kind == kind] for kind in KINDS}
    if not steps[CONTRAST] or len(steps["pitch"]) < MIN_CONTROL_PAIRS:
        return "too few usable brightness or pitch pairs"
    if median(steps["pitch"]) < MIN_PITCH_STEP_ST:
        return "the pitch pairs did not raise pitch by two semitones"
    if median(map(abs, steps[CONTRAST])) > median(steps["pitch"]):
        return "pitch moved more in the brightness pairs than in the pitch pairs"
    weak = [fake.meter for fake in fakes if fake.pairs < MIN_CONTRAST_PAIRS]
    if weak:
        return f"a fake meter has too few numbers: {', '.join(weak)}"
    loudness = next(fake for fake in fakes if fake.meter == "loudness")
    if loudness.shift is not None and abs(loudness.shift) > max(
        loudness.controls.values(), default=0.0
    ):
        return "loudness moved more in the brightness pairs than in any other pairs"
    for kind in ("weight", "breathiness"):
        answers = [pair.heard for pair in pairs if pair.kind == kind and pair.heard is not None]
        if answers and sum(answers) < MIN_CONTROL_PAIRS:
            return f"the listener did not hear the {kind} change"
    passed = [fake.meter for fake in fakes if fake.verdict == "PASS"]
    if passed:
        return f"a fake meter passed too: {', '.join(passed)}"
    return None


def judge(pairs: Sequence[Pair]) -> tuple[dict[str, Verdict], str | None]:
    """Every meter's verdict and the session's own problem, if it has one.

    A brightness pair the listener did not hear as intended leaves the session for every
    meter. A session with a problem keeps its FAIL verdicts and turns each PASS into
    CANNOT TELL.
    """
    kept = [pair for pair in pairs if pair.kind != CONTRAST or pair.heard is not False]
    verdicts = {meter: judge_meter(meter, kept) for meter in (*READINGS, *FAKES)}
    problem = session_problem(kept, [verdicts[fake] for fake in FAKES])
    if problem:
        for meter in READINGS:
            verdict = verdicts[meter]
            if verdict.verdict == "PASS":
                verdicts[meter] = Verdict(
                    meter,
                    "CANNOT TELL",
                    problem,
                    verdict.pairs,
                    verdict.correct,
                    verdict.shift,
                    verdict.controls,
                )
    return verdicts, problem
