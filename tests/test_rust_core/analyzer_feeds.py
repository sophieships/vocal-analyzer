"""The published packet fields each tied decision of the reference analyzer feeds.

``test_analyzer_parity.py`` waives a difference in a field only where a tie in the same
packet feeds it, or a state-carrying tie in an earlier packet of the stream does (a flip).
``FEEDS`` names, for each kind of tie, those two sets of fields; ``fed`` resolves them
against the reference's and the binding's packets.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

# A pseudo-field: the estimate is unavailable on exactly one side, so every field of the
# section differs; ``fed`` expands it to them only then.
AVAILABILITY = "quality availability"
QUALITY_FIELDS = (
    *("confidence", "reasons", "periodicity", "brightness"),
    "spectral_slope_db_per_octave",
)
QUALITY_PERIODICITY = ("quality.periodicity", "quality.confidence", AVAILABILITY)
PITCH = (
    *(f"frame.{key}" for key in ("voiced", "confidence", "reasons", "f0_hz")),
    "rolling.*",
    "sibilants.*",
    "resonance.*",
    "exercise.* pitch_hz",
)
SIBILANTS = ("sibilants.*",)
RESONANCE = ("resonance.*", "exercise.* formant_dispersion_hz")
FEEDS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "analyzer pitch": (PITCH, PITCH),
    "standalone confidence": (PITCH, PITCH),
    "lower-octave support": (PITCH, PITCH),
    "high confidence label": (("frame.confidence",), ()),
    "moderate confidence label": (("frame.confidence",), ()),
    "frame periodicity": (SIBILANTS, SIBILANTS),
    "sibilant frame": (SIBILANTS, SIBILANTS),
    "quality pitch": (QUALITY_PERIODICITY, ()),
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
    "resonance pitch": (RESONANCE, RESONANCE),
    "formant_peaks pitch": (RESONANCE, RESONANCE),
    "resonance row voicing": (RESONANCE, RESONANCE),
    "resonance row formants": (RESONANCE, RESONANCE),
    "exercise within target": (
        tuple(f"exercise.{key}" for key in ("within_target", "score", "reasons", "reason")),
        (),
    ),
}
"""Per kind of tie: the fields it feeds in its own packet, and in later packets.

"section.*" is every field of the section, or the section itself where it is null;
"exercise.*" with a metric applies only to an exercise scored on that metric, the only
input of the score each one feeds. Line numbers are those of
``src/vocal_analyzer/realtime/quality.py``.

- The analyzer's estimate sets the frame's pitch, which the rolling stats, the sibilant
  voicing veto and a pitch score read, and its voicing reaches the gate, whose
  ``min_voiced_rms`` the resonance rows read in the same packet. Its state (the prior,
  the override and conflict timers, the trusted anchors, the gate and every accumulator
  the pitch feeds) carries all of that into later packets.
- The confidence labels feed ``frame.confidence`` alone.
- ``frame periodicity`` and ``sibilant frame`` feed the sibilants, and their state.
- Quality: the lag decisions of its own ``estimate_f0`` call (``quality pitch``, and
  counted again as ``quality pitch lag``) set the periodicity (``:47-48``), which the
  floor (``:49-50``), the label (``:56``) and its rounding (``:58``) read. The level
  gate (``:44-45``) and the floor decide availability. The valid-bin set (``:71``) feeds
  brightness (``:74``, ``:77``) and the slope (``:79-86``), and availability through
  ``not np.any(valid)`` (``:72-73``) and the slope's two bins (``:81-82``, ``:53-54``):
  ``quality_trace`` marks a ``spectral availability`` tie when the bins it settles are
  fewer than two and the tied ones could make up two. The total power (``:74``) feeds
  brightness (``:77``) and availability (``:75-76``). Periodicity, the label and the
  reasons read neither while both estimates are available; the estimate carries no
  state.
- The resonance site's and the formant peaks' ``estimate_f0`` calls and the resonance
  rows feed the resonance and a dispersion score, and the accumulator's state.
- ``exercise within target``: a cents error within tau of the tolerance feeds the
  verdict, the score and its reasons.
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


def waived(item: str, fields: set[str]) -> bool:
    """Whether ``item`` ("section.key", or the section) is among ``fields``."""
    section = item.split(".")[0]
    return item in fields or f"{section}.*" in fields
