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

Issue #100.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from types import MappingProxyType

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

    def target_state(self, metric: str, value: float | None) -> str | None:
        band = self.target_bands.get(metric)
        if value is None or band is None:
            return None
        return "in" if band.low <= value <= band.high else "below" if value < band.low else "above"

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
            key: (
                "center"
                if key == EXPRESSIVENESS_METRIC
                else {"feminine": "up", "masculine": "down", "androgynous": "center"}[label]
            )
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

_REFERENCE_METRICS: frozenset[str] = frozenset({PITCH_METRIC, RESONANCE_METRIC})


FEMININE_REFERENCE = VoiceGoalProfile(
    key="feminine_reference",
    display_name="Feminine reference",
    description="Bands for pitch, resonance and expressiveness.",
    metric_targets=_BANDS,
    target_labels=MappingProxyType(
        {
            PITCH_METRIC: "feminine",
            RESONANCE_METRIC: "feminine",
            EXPRESSIVENESS_METRIC: "feminine",
        }
    ),
    classify_metrics=_REFERENCE_METRICS,
    target_bands=MappingProxyType(
        {
            PITCH_METRIC: Range("Feminine target", 165, 255),
            RESONANCE_METRIC: Range("Feminine target", 1175, 1300),
            EXPRESSIVENESS_METRIC: EXPRESSIVENESS_RANGES.feminine,
        }
    ),
)

MASCULINE_REFERENCE = VoiceGoalProfile(
    key="masculine_reference",
    display_name="Masculine reference",
    description="Bands for pitch, resonance and expressiveness.",
    metric_targets=_BANDS,
    target_labels=MappingProxyType(
        {
            PITCH_METRIC: "masculine",
            RESONANCE_METRIC: "masculine",
            EXPRESSIVENESS_METRIC: "masculine",
        }
    ),
    classify_metrics=_REFERENCE_METRICS,
    target_bands=MappingProxyType(
        {
            PITCH_METRIC: Range("Masculine target", 90, 155),
            RESONANCE_METRIC: Range("Masculine target", 990, 1100),
            EXPRESSIVENESS_METRIC: EXPRESSIVENESS_RANGES.masculine,
        }
    ),
)

# The androgynous pitch target is the androgynous reference range itself:
# 145-175 Hz, the range clinical guidance most often gives as gender-neutral
# (Davies, Papp & Antoni 2015; ASHA Practice Portal), a convention without a
# listener test behind it.
ANDROGYNOUS_REFERENCE = VoiceGoalProfile(
    key="androgynous_reference",
    display_name="Androgynous reference",
    description="Bands for pitch, resonance and expressiveness.",
    metric_targets=_BANDS,
    target_labels=MappingProxyType(
        {
            PITCH_METRIC: "androgynous",
            RESONANCE_METRIC: "androgynous",
            EXPRESSIVENESS_METRIC: "androgynous",
        }
    ),
    classify_metrics=_REFERENCE_METRICS,
    target_bands=MappingProxyType(
        {
            PITCH_METRIC: Range("Androgynous target", 145, 175),
            RESONANCE_METRIC: Range("Androgynous target", 1100, 1175),
            EXPRESSIVENESS_METRIC: EXPRESSIVENESS_RANGES.androgynous,
        }
    ),
)

CUSTOM_TRACKING_ONLY = VoiceGoalProfile(
    key="custom_tracking_only",
    display_name="Tracking only",
    description="No bands; your numbers over time.",
    metric_targets=_BANDS,
    target_labels=MappingProxyType({}),
    classify_metrics=frozenset(),
)


BUILTIN_PROFILES: Mapping[str, VoiceGoalProfile] = MappingProxyType(
    {
        FEMININE_REFERENCE.key: FEMININE_REFERENCE,
        MASCULINE_REFERENCE.key: MASCULINE_REFERENCE,
        ANDROGYNOUS_REFERENCE.key: ANDROGYNOUS_REFERENCE,
        CUSTOM_TRACKING_ONLY.key: CUSTOM_TRACKING_ONLY,
    }
)

# The profile a stored result carries when its payload has no ``goal_profile``
# key, and the engine's default. Results analyzed under it omit the key, so it
# must stay feminine for stored history and benchmark baselines to read back
# unchanged. It is not the default for a person who has not chosen a goal.
LEGACY_RESULT_PROFILE_KEY = FEMININE_REFERENCE.key

# The profile for a person who has not chosen a goal: no reference bands and
# no reference labels until they pick one.
UNCHOSEN_PROFILE_KEY = CUSTOM_TRACKING_ONLY.key


def validate_profile_key(key: str) -> str:
    """Verify ``key`` matches a built-in profile, returning it unchanged.

    Single source of truth for the profile-validation error message so all
    entry points (CLI, web, config load/save, AnalysisConfig) report the
    same wording. Callers wanting Rich/HTTP framing should catch
    ``ValueError`` and reformat the exception text.
    """
    if key not in BUILTIN_PROFILES:
        valid = ", ".join(sorted(BUILTIN_PROFILES))
        raise ValueError(f"Unknown voice goal profile {key!r}. Valid profiles: {valid}.")
    return key


def get_profile(key: str) -> VoiceGoalProfile:
    """Look up a built-in profile by key. Raises on unknown."""
    return BUILTIN_PROFILES[validate_profile_key(key)]


# --- Effective-profile resolution (the editability keystone) -----------------


@dataclass(frozen=True)
class BandOverride:
    """A user override of a metric's target band (low/high only).

    Kept in ``models`` (not the web layer's richer ``TargetOverride``, which
    also carries an exercise ``anchor``) so ``resolve_effective_profile`` stays
    a pure model operation with no web dependency. Either bound may be ``None``
    to leave that edge at the base profile's value.
    """

    low: float | None = None
    high: float | None = None


def resolve_effective_profile(
    base: VoiceGoalProfile,
    overrides: Mapping[str, BandOverride] | None = None,
    *,
    show_classification: bool = True,
) -> VoiceGoalProfile:
    """Resolve independent personal targets and reference-label display policy."""
    targets = dict(base.target_bands)
    for metric_key, override in (overrides or {}).items():
        existing = targets.get(metric_key)
        if existing is None:
            continue
        low = existing.low if override.low is None else override.low
        high = existing.high if override.high is None else override.high
        if low < high:
            targets[metric_key] = replace(existing, low=low, high=high)
    return replace(
        base,
        target_bands=targets,
        classify_metrics=base.classify_metrics if show_classification else frozenset(),
    )
