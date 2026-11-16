"""The published packet fields each tied decision of the reference analyzer feeds.

``FEEDS`` names, for each tie, the fields it feeds in its own packet and those it
carries into later packets of the stream; ``fed`` resolves them against a packet.
``generate_packet_fixtures.py`` asserts that every alternative it computes for a tie is
for a field the tie feeds in its own packet, and records the carried fields, where
``packet_fixture.compare_stream`` counts a later difference as a flip.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from tests.test_rust_core.pitch_trace import LAG_DECISIONS, VOICING_DECISIONS


def _fields(section: str, *keys: str) -> tuple[str, ...]:
    return tuple(f"{section}.{key}" for key in keys)


def _scores(metric: str) -> tuple[str, ...]:
    """The results of an exercise score on ``metric``; its identity and target never."""
    keys = ("observed_value", "error", "within_target", "score", "reasons", "reason")
    return tuple(f"exercise.{key} {metric}" for key in keys)


# A pseudo-field: the estimate is unavailable on exactly one side, so every field of the
# section differs; ``fed`` expands it to them only then.
AVAILABILITY = "quality availability"
QUALITY_FIELDS = (
    *("confidence", "reasons", "periodicity", "brightness"),
    "spectral_slope_db_per_octave",
)
ROLLING_F0 = _fields(
    "rolling",
    *(f"{name}_f0_hz" for name in ("median", "p5", "p25", "p75", "p95", "iqr")),
    "std_dev_semitones",
    "pitch_dynamism_quotient",
)
SIBILANTS = _fields(
    "sibilants",
    *("confidence", "reasons", "center_of_gravity_hz", "spread_hz", "skewness", "kurtosis"),
    *("segment_count", "total_duration_s"),
)
RESONANCE = (
    *_fields("resonance", "confidence", "reasons", "f1_median_hz", "f2_median_hz"),
    *_fields("resonance", "f3_median_hz", "formant_dispersion_hz"),
    *_scores("formant_dispersion_hz"),
)
PITCH_DECISION = (
    *_fields("frame", "voiced", "confidence", "reasons", "f0_hz"),
    *_fields("rolling", "confidence", "reasons", "percentage_voiced"),
    *ROLLING_F0,
    *SIBILANTS,
    *RESONANCE,
    *_scores("pitch_hz"),
)
PITCH_ROUNDING = ("frame.f0_hz", *ROLLING_F0, *SIBILANTS, *_scores("pitch_hz"))
QUALITY_PERIODICITY = ("quality.periodicity", "quality.confidence", AVAILABILITY)
ESTIMATE_DECISIONS = (*LAG_DECISIONS, *VOICING_DECISIONS)
FEEDS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    **{f"analyzer pitch: {name}": (PITCH_DECISION, PITCH_DECISION) for name in ESTIMATE_DECISIONS},
    "analyzer pitch: rounding": (PITCH_ROUNDING, PITCH_DECISION),
    "standalone confidence": (PITCH_DECISION, PITCH_DECISION),
    "lower-octave support": (PITCH_DECISION, PITCH_DECISION),
    "high confidence label": (("frame.confidence",), ()),
    "moderate confidence label": (("frame.confidence",), ()),
    "frame periodicity": (SIBILANTS, SIBILANTS),
    "sibilant frame": (SIBILANTS, SIBILANTS),
    **{f"quality pitch: {name}": (QUALITY_PERIODICITY, ()) for name in LAG_DECISIONS},
    **{f"quality pitch: {name}": ((), ()) for name in (*VOICING_DECISIONS, "rounding")},
    "quality pitch lag": (QUALITY_PERIODICITY, ()),
    "quality level gate": ((AVAILABILITY,), ()),
    "quality periodicity floor": ((AVAILABILITY,), ()),
    "quality confidence label": (("quality.confidence",), ()),
    "quality periodicity rounding": (("quality.periodicity",), ()),
    "quality valid bins": (("quality.brightness", "quality.spectral_slope_db_per_octave"), ()),
    "quality spectral availability": ((AVAILABILITY,), ()),
    "quality total power": (("quality.brightness", AVAILABILITY), ()),
    "quality brightness rounding": (("quality.brightness",), ()),
    "quality slope rounding": (("quality.spectral_slope_db_per_octave",), ()),
    **{
        f"{site} pitch: {name}": (RESONANCE, RESONANCE)
        for site in ("resonance", "formant_peaks")
        for name in (*ESTIMATE_DECISIONS, "rounding")
    },
    "resonance row voicing": (RESONANCE, RESONANCE),
    "resonance row formants": (RESONANCE, RESONANCE),
    "exercise within target": (
        _fields("exercise", "within_target", "score", "reasons", "reason"),
        (),
    ),
}
"""Per tie: the fields it feeds in its own packet, and in later packets of its stream.

Line numbers are those of ``src/vocal_analyzer/realtime/``.

- ``analyzer pitch: <decision>``, a lag or voicing decision inside ``estimate_f0``
  (``pitch_trace``), the standalone confidence (``analyzer.py:394``) and the lower-octave
  support (``:322``, ``:372``) decide the frame's voicing, F0 and ambiguity
  (``:405-422``, ``:460-477``). The rolling stats read the estimate (``:492``), the
  sibilant veto its voicing and F0 (``:511-521``), the gate its voicing (``:255``), whose
  ``min_voiced_rms`` the resonance rows read in the same packet (``:549``), and the score
  the frame (``:561-570``): a score's results on either metric, never its exercise id,
  timestamp, metric, target, unit or schema. The prior (``:425``), the anchors
  (``:412``), the timers and every accumulator carry all of it into later packets.
- ``analyzer pitch: rounding``: ``round(f0, 2)`` (``pitch.py:326-328``) is
  ``frame.f0_hz`` and the value the rolling stats' F0 statistics
  (``rolling_stats.py:83``, ``:141-158``), the sibilant veto's lag (``pitch.py:108``) and
  a pitch score's results read. The frame's voicing, label and reasons, the rolling
  counts and labels, the gate and the resonance read the voicing and the confidence
  alone. The context margin (``analyzer.py:404``) and the octave ratios (``:297``,
  ``:315``, ``:369``) compare rounded values and can move the voicing and the
  ambiguity; they have no trace, so a flip there fails the test. The prior and the
  anchors hold the rounded value (``:412``, ``:425``), so in later packets the tie feeds
  what a decision does.
- The confidence labels (``analyzer.py:595-598``) feed ``frame.confidence`` alone.
- ``frame periodicity`` and ``sibilant frame`` feed the sibilants, and their state.
- Quality (``quality.py``): its own ``estimate_f0`` call's lag decisions
  (``quality pitch: <lag decision>``, counted again as ``quality pitch lag``) set the
  periodicity (``:47-48``), which the floor (``:49-50``), the label (``:56``) and its
  rounding (``:58``) read; its voicing decisions and F0 rounding feed nothing, as
  quality reads the confidence alone. The level gate (``:44-45``) and the floor decide
  availability. The valid-bin set (``:71``) feeds brightness (``:74``, ``:77``) and the
  slope (``:79-86``), and availability through ``not np.any(valid)`` (``:72-73``) and
  the slope's two bins (``:81-82``, ``:53-54``): ``quality_trace`` marks a
  ``spectral availability`` tie when the bins it settles are fewer than two and the tied
  ones could make up two. The total power (``:74``) feeds brightness (``:77``) and
  availability (``:75-76``). Periodicity, the label and the reasons read neither while
  both estimates are available; the estimate carries no state.
- The resonance site's and the formant peaks' ``estimate_f0`` calls and the resonance
  rows feed the resonance and a dispersion score, and the accumulator's state.
- ``exercise within target``: a cents error within tau of the tolerance feeds the
  verdict, the score and its reasons.

A field "exercise.<key> <metric>" applies only to a score on that metric.
"""


def fed(patterns: Iterable[str], reference: dict[str, Any], packet: dict[str, Any]) -> set[str]:
    """The fields ``patterns`` waive between ``reference`` and ``packet``."""
    score = reference.get("exercise")
    metric = score["metric"] if isinstance(score, dict) else None
    result: set[str] = set()
    for pattern in patterns:
        if pattern == AVAILABILITY:
            sides = {side["quality"]["confidence"] == "unavailable" for side in (reference, packet)}
            if len(sides) == 2:
                result.update(f"quality.{key}" for key in QUALITY_FIELDS)
            continue
        field_, _, scored_on = pattern.partition(" ")
        if not scored_on or scored_on == metric:
            result.add(field_)
    return result
