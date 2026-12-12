"""Voice goal profiles — selectable reference overlays.

Profiles let users pick which target bands the UI overlays on
their measurements, on top of the shared `PITCH_RANGES` /
`FORMANT_DISPERSION_RANGES` classification bins. `feminine_reference`
remains the default; `masculine_reference`,
`androgynous_reference`, and `custom_tracking_only` are peer
overlays.

Profiles do NOT affect acoustic extraction — only how the resulting
numbers are interpreted and labeled. A profile change re-renders
existing measurements; it never re-measures.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Any

from vocal_analyzer.models.ranges import (
    EXPRESSIVENESS_RANGES,
    FORMANT_DISPERSION_RANGES,
    PITCH_RANGES,
    SPECTRAL_TILT_RANGES,
    MetricRanges,
    Range,
)

# Canonical metric keys used by profiles. Matches the keys that
# `build_metric_evidence` and `build_metric_displays` already use,
# so renderers can cross-reference profile data and evidence data
# without translation tables.
PITCH_METRIC = "pitch"
RESONANCE_METRIC = "resonance"
SPECTRAL_TILT_METRIC = "spectral_tilt"
EXPRESSIVENESS_METRIC = "expressiveness"


@dataclass(frozen=True)
class VoiceGoalProfile:
    """A named overlay of reference bands plus per-metric targets.

    All reference profiles share the same classification bins
    (`PITCH_RANGES`, `FORMANT_DISPERSION_RANGES`), which describe where
    a value sits relative to published population norms. Each profile's
    `target_bands` are its practice goal and are set explicitly, so a
    target can be wider than, or overlap, the bin that shares its label.

    `metric_targets` and `target_labels` are wrapped in
    `MappingProxyType` to prevent accidental mutation through the
    frozen instance. `classify_metrics` is a `frozenset`.
    """

    key: str
    display_name: str
    description: str
    metric_targets: Mapping[str, MetricRanges]
    target_labels: Mapping[str, str]
    classify_metrics: frozenset[str]

    target_bands: Mapping[str, Range] = field(default_factory=dict)
    target_directions: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.metric_targets, MappingProxyType):
            object.__setattr__(
                self,
                "metric_targets",
                MappingProxyType(dict(self.metric_targets)),
            )
        if not isinstance(self.target_labels, MappingProxyType):
            object.__setattr__(
                self,
                "target_labels",
                MappingProxyType(dict(self.target_labels)),
            )
        if not isinstance(self.classify_metrics, frozenset):
            object.__setattr__(
                self,
                "classify_metrics",
                frozenset(self.classify_metrics),
            )
        # Cross-field invariants: every metric named in classify_metrics
        # or target_labels must also have a band in metric_targets.
        # Renderers index metric_targets after gating on classify_metrics,
        # so a stray name there would surface as a KeyError deep in
        # display code rather than at construction.
        missing_classify = self.classify_metrics - self.metric_targets.keys()
        if missing_classify:
            raise ValueError(
                "classify_metrics references metrics with no metric_targets "
                f"entry: {sorted(missing_classify)}"
            )
        missing_labels = self.target_labels.keys() - self.metric_targets.keys()
        if missing_labels:
            raise ValueError(
                "target_labels references metrics with no metric_targets "
                f"entry: {sorted(missing_labels)}"
            )

        missing_bands = self.target_bands.keys() - self.target_labels.keys()
        if missing_bands:
            raise ValueError(
                "target_bands references metrics with no target_labels "
                f"entry: {sorted(missing_bands)}"
            )
        directions = self.target_directions or {
            key: ("center" if key == EXPRESSIVENESS_METRIC else _DIRECTIONS[label])
            for key, label in self.target_labels.items()
        }
        object.__setattr__(self, "target_bands", MappingProxyType(dict(self.target_bands)))
        object.__setattr__(self, "target_directions", MappingProxyType(dict(directions)))


_BANDS: Mapping[str, MetricRanges] = MappingProxyType(
    {
        PITCH_METRIC: PITCH_RANGES,
        RESONANCE_METRIC: FORMANT_DISPERSION_RANGES,
        SPECTRAL_TILT_METRIC: SPECTRAL_TILT_RANGES,
        EXPRESSIVENESS_METRIC: EXPRESSIVENESS_RANGES,
    }
)


def _profile(data: dict[str, Any]) -> VoiceGoalProfile:
    bands = data.pop("target_bands")
    return VoiceGoalProfile(
        **data,
        metric_targets=_BANDS,
        target_bands={name: Range(**band) for name, band in bands.items()},
    )


def _request(action: str, **fields: object) -> Any:
    request = json.dumps({"action": action, **fields})
    if sys.platform == "emscripten":
        from pyodide.ffi import JsException

        from __main__ import _goal_profile_json

        try:
            return json.loads(_goal_profile_json(request))
        except JsException as error:
            if error.name != "RangeError":
                raise
            raise ValueError(error.message) from error

    from vocal_analyzer_core import goal_profile_json

    return json.loads(goal_profile_json(request))


# The isolated wheel build renders documentation before the native binding is installed.
# Pyodide uses the same data, generated by scripts/dump_browser_catalog.py.
_CATALOG = MappingProxyType(
    {
        data["key"]: _profile(data)
        for data in json.loads(Path(__file__).with_name("goal_profiles.json").read_text())
    }
)


def builtin_goal_profiles() -> Mapping[str, VoiceGoalProfile]:
    return _CATALOG


def validate_goal_profile_key(key: str) -> str:
    validated: str = _request("validate", key=key)
    return validated


def profile_for(key: str) -> VoiceGoalProfile:
    return _CATALOG[validate_goal_profile_key(key)]


FEMININE_REFERENCE = _CATALOG["feminine_reference"]
MASCULINE_REFERENCE = _CATALOG["masculine_reference"]
ANDROGYNOUS_REFERENCE = _CATALOG["androgynous_reference"]
CUSTOM_TRACKING_ONLY = _CATALOG["custom_tracking_only"]
_DIRECTIONS = {
    profile.target_labels[PITCH_METRIC]: profile.target_directions[PITCH_METRIC]
    for profile in (FEMININE_REFERENCE, MASCULINE_REFERENCE, ANDROGYNOUS_REFERENCE)
}


# The profile a stored result carries when its payload has no ``goal_profile``
# key, and the engine's default. Results analyzed under it omit the key, so it
# must stay feminine for stored history and benchmark baselines to read back
# unchanged. It is not the default for a person who has not chosen a goal.
LEGACY_RESULT_PROFILE_KEY = FEMININE_REFERENCE.key

# The profile for a person who has not chosen a goal: no reference bands and
# no reference labels until they pick one.
UNCHOSEN_PROFILE_KEY = CUSTOM_TRACKING_ONLY.key


@dataclass(frozen=True)
class BandOverride:
    """A user override of a metric's target band (low/high only).

    Kept in ``models`` (not the web layer's richer ``TargetOverride``, which
    also carries an exercise ``anchor``) so ``resolve_goal_profile`` stays
    a pure model operation with no web dependency. Either bound may be ``None``
    to leave that edge at the base profile's value.
    """

    low: float | None = None
    high: float | None = None


def resolve_goal_profile(
    base: VoiceGoalProfile,
    overrides: Mapping[str, BandOverride] | None = None,
    *,
    show_classification: bool = True,
) -> VoiceGoalProfile:
    """Apply overrides to the built-in profile selected by ``base.key``."""
    return _profile(
        _request(
            "resolve",
            key=base.key,
            overrides={name: vars(bounds) for name, bounds in (overrides or {}).items()},
            show_classification=show_classification,
        )
    )


def goal_profile_target_state(
    profile: VoiceGoalProfile, metric: str, value: float | None
) -> str | None:
    band = profile.target_bands.get(metric)
    state: str | None = _request("state", band=vars(band) if band else None, value=value)
    return state
