"""Voice goal profiles — selectable reference overlays.

Profiles let users pick which reference bands the UI overlays on
their measurements. Today's hardcoded `PITCH_RANGES` /
`FORMANT_DISPERSION_RANGES` are wrapped as the `feminine_reference`
profile and remain the default; `masculine_reference`,
`androgynous_reference`, and `custom_tracking_only` are peer
overlays.

Profiles do NOT affect acoustic extraction — only how the resulting
numbers are interpreted and labelled. A profile change re-renders
existing measurements; it never re-measures.

Issue #100. Architecture sketch in `docs/design/metric-model-v3.md`.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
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
# `_build_metric_evidence` and `build_metric_displays` already use,
# so renderers can cross-reference profile data and evidence data
# without translation tables.
PITCH_METRIC = "pitch"
RESONANCE_METRIC = "resonance"
SPECTRAL_TILT_METRIC = "spectral_tilt"
EXPRESSIVENESS_METRIC = "expressiveness"


@dataclass(frozen=True)
class VoiceGoalProfile:
    """A named overlay of reference bands plus per-metric targets.

    All reference profiles share the same underlying band data
    (`PITCH_RANGES`, `FORMANT_DISPERSION_RANGES`); they differ in
    which band is the user's target and which metrics get a band
    label at all.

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
    description=(
        "Overlay the feminine reference band on pitch and resonance. "
        "Default profile; preserves the historical interpretation."
    ),
    metric_targets=_BANDS,
    target_labels=MappingProxyType(
        {
            PITCH_METRIC: "feminine",
            RESONANCE_METRIC: "feminine",
            EXPRESSIVENESS_METRIC: "feminine",
        }
    ),
    classify_metrics=_REFERENCE_METRICS,
)

MASCULINE_REFERENCE = VoiceGoalProfile(
    key="masculine_reference",
    display_name="Masculine reference",
    description=("Overlay the masculine reference band on pitch and resonance."),
    metric_targets=_BANDS,
    target_labels=MappingProxyType(
        {
            PITCH_METRIC: "masculine",
            RESONANCE_METRIC: "masculine",
            EXPRESSIVENESS_METRIC: "masculine",
        }
    ),
    classify_metrics=_REFERENCE_METRICS,
)

ANDROGYNOUS_REFERENCE = VoiceGoalProfile(
    key="androgynous_reference",
    display_name="Androgynous reference",
    description=("Overlay the androgynous reference band on pitch and resonance."),
    metric_targets=_BANDS,
    target_labels=MappingProxyType(
        {
            PITCH_METRIC: "androgynous",
            RESONANCE_METRIC: "androgynous",
            EXPRESSIVENESS_METRIC: "androgynous",
        }
    ),
    classify_metrics=_REFERENCE_METRICS,
)

CUSTOM_TRACKING_ONLY = VoiceGoalProfile(
    key="custom_tracking_only",
    display_name="Tracking only (no target)",
    description=(
        "Render raw measurements with no reference band overlay. Use "
        "this profile to track changes over time without committing "
        "to a target."
    ),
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

DEFAULT_PROFILE_KEY = FEMININE_REFERENCE.key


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

# The MetricRanges fields that name an overridable reference band. A profile's
# target_labels value is always one of these by construction; the set lets
# resolution guard its reflective getattr/replace and stay total.
_BAND_FIELDS: frozenset[str] = frozenset({"masculine", "androgynous", "feminine"})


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
    """Compose a base profile with user overrides into the effective profile.

    This is the single funnel every downstream consumer reads (classification,
    the spectrum bands, the timeline zones, realtime scoring, exercises), so
    editable targets and the gender-coding toggle need no per-consumer rewrite:

    - Each ``overrides`` entry reshapes the band the base profile *targets* for
      that metric (named by ``base.target_labels``). A profile that names no
      target band for the metric (e.g. ``CUSTOM_TRACKING_ONLY``) has nothing to
      reshape, so the override is a no-op. An override with an inverted or
      degenerate band is likewise ignored rather than raising — the Settings
      write path validates edits; resolution stays total.
    - ``show_classification=False`` empties ``classify_metrics`` (gender coding
      off) while keeping the target bands intact — the same mechanism as the
      built-in ``CUSTOM_TRACKING_ONLY`` profile, but with the target band still
      available for the meters/timeline.

    With no overrides and ``show_classification=True`` this is **behavior-
    preserving**: it returns a profile equivalent to ``base``.
    """
    new_targets = dict(base.metric_targets)
    for metric_key, override in (overrides or {}).items():
        base_ranges = new_targets.get(metric_key)
        if base_ranges is None:
            continue  # unknown metric — ignore
        if override.low is None and override.high is None:
            continue  # nothing to reshape
        # Only reshape the band the base profile actually targets. A profile
        # that names no target band for this metric (e.g. CUSTOM_TRACKING_ONLY)
        # has nothing to reshape, so the override is a no-op rather than us
        # silently editing an arbitrary band. _BAND_FIELDS guards the reflective
        # getattr/replace so a stray label can never crash this total function.
        band_name = base.target_labels.get(metric_key)
        if band_name not in _BAND_FIELDS:
            continue
        existing: Range = getattr(base_ranges, band_name)
        new_low = override.low if override.low is not None else existing.low
        new_high = override.high if override.high is not None else existing.high
        if not new_low < new_high:
            continue  # degenerate band — keep the base, let Settings validate
        reshaped = replace(existing, low=new_low, high=new_high)
        new_targets[metric_key] = replace(
            base_ranges,
            **{band_name: reshaped},  # type: ignore[arg-type]
        )

    classify = base.classify_metrics if show_classification else frozenset()
    return VoiceGoalProfile(
        key=base.key,
        display_name=base.display_name,
        description=base.description,
        metric_targets=new_targets,
        target_labels=base.target_labels,
        classify_metrics=classify,
    )
