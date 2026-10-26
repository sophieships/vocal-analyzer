"""Voice goal profiles — selectable reference overlays.

Profiles let users pick which target bands the UI overlays on
their measurements, on top of the shared `PITCH_RANGES` /
`FORMANT_DISPERSION_RANGES` classification bins. `feminine_reference`
remains the default; `masculine_reference`,
`androgynous_reference`, and `custom_tracking_only` are peer
overlays.

Profiles do NOT affect acoustic extraction — only how the resulting
numbers are interpreted and labelled. A profile change re-renders
existing measurements; it never re-measures.

Issue #100.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from decimal import ROUND_HALF_UP, Decimal, localcontext
from math import inf, isfinite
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
    description=(
        "Overlay targets for pitch, resonance, and expressiveness. "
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
    description=("Overlay targets for pitch, resonance, and expressiveness."),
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

# The androgynous pitch target is wider than the androgynous classification
# bin (155-165 Hz), which is only the gap between typical adult male and
# female speaking pitch. 145-175 Hz is the range clinical guidance most often
# gives as gender-neutral (Davies, Papp & Antoni 2015; ASHA Practice Portal),
# a convention without a listener test behind it. A 10 Hz band is also
# narrower than one speaker's sentence-to-sentence spread (4-6 Hz SD in the
# benchmark baseline), so it could not be hit reliably.
ANDROGYNOUS_REFERENCE = VoiceGoalProfile(
    key="androgynous_reference",
    display_name="Androgynous reference",
    description=("Overlay targets for pitch, resonance, and expressiveness."),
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


def profile_from_snapshot(snapshot: Mapping[str, Any]) -> VoiceGoalProfile | None:
    """Rebuild the effective profile a report's provenance recorded (ADR 0004).

    The snapshot's bands already carry the overrides in force at analysis time.
    Returns None for a profile key that is no longer built in.
    """
    base = BUILTIN_PROFILES.get(snapshot.get("key", ""))
    if base is None:
        return None
    bands = {
        metric: Range(
            label=base.target_bands[metric].label if metric in base.target_bands else "custom",
            low=float(band["low"]),
            high=float(band["high"]),
        )
        for metric, band in snapshot["target_bands"].items()
    }
    return replace(
        base, target_bands=bands, target_directions=dict(snapshot["target_directions"])
    )


def same_targets(a: VoiceGoalProfile, b: VoiceGoalProfile) -> bool:
    """Whether two profiles have the same key, target bands and directions."""
    def bands(profile: VoiceGoalProfile) -> dict[str, tuple[float, float]]:
        return {metric: (band.low, band.high) for metric, band in profile.target_bands.items()}

    return (
        a.key == b.key
        and bands(a) == bands(b)
        and dict(a.target_directions) == dict(b.target_directions)
    )


def _finite_float(value: float | int) -> float:
    try:
        number = float(value)
    except OverflowError:
        number = inf
    if isinstance(value, bool) or not isfinite(number):
        raise ValueError("fingerprint numbers must be finite numbers")
    return number


def _canonical_tenth(value: float | int) -> str:
    decimal = Decimal(str(_finite_float(value)))
    with localcontext() as context:
        context.prec = max(28, decimal.adjusted() + 3)
        rounded = decimal.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return format(abs(rounded) if rounded == 0 else rounded, ".1f")


def effective_goal_fingerprint(
    profile_key: str,
    pitch_low: float | None,
    pitch_high: float | None,
    resonance_low: float | None,
    resonance_high: float | None,
    pitch_direction: str | None,
    resonance_direction: str | None,
    rule_version: int,
) -> str:
    """Hash the effective bands and directions, independent of display preferences."""
    if isinstance(rule_version, bool) or not isinstance(rule_version, int):
        raise ValueError("rule_version must be an integer")
    bands = [pitch_low, pitch_high, resonance_low, resonance_high]
    values = [
        profile_key,
        *("null" if v is None else _canonical_tenth(v) for v in bands),
        pitch_direction,
        resonance_direction,
        str(rule_version),
    ]
    canonical = "|".join("null" if v is None else v for v in values)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def _canonical_number(value: float | int) -> str:
    """Format a number the way JavaScript's Number.prototype.toString does.

    Both languages print the shortest digits that round-trip; this applies the
    ECMAScript layout rules to Python's digits so the two canonical strings agree.
    """
    number = _finite_float(value)
    if number == 0:
        return "0"
    _, raw_digits, exponent = Decimal(repr(abs(number))).as_tuple()
    digits = "".join(map(str, raw_digits)).rstrip("0")
    assert isinstance(exponent, int)
    point = exponent + len(raw_digits)  # value = 0.digits * 10**point
    prefix = "-" if number < 0 else ""
    if len(digits) <= point <= 21:
        body = digits + "0" * (point - len(digits))
    elif 0 < point <= 21:
        body = digits[:point] + "." + digits[point:]
    elif -6 < point <= 0:
        body = "0." + "0" * -point + digits
    else:
        mantissa = digits[0] + ("." + digits[1:] if len(digits) > 1 else "")
        body = f"{mantissa}e{point - 1:+d}"
    return prefix + body


def canonical_definition(payload: Mapping[str, object]) -> str:
    """Serialize a definition as sorted, whitespace-free JSON with JavaScript number formatting."""

    def canonical(value: object) -> str:
        if isinstance(value, bool) or value is None or isinstance(value, str):
            return json.dumps(value, ensure_ascii=False)
        if isinstance(value, (int, float)):
            return _canonical_number(value)
        if isinstance(value, Mapping):
            return (
                "{"
                + ",".join(
                    json.dumps(key, ensure_ascii=False) + ":" + canonical(value[key])
                    for key in sorted(value)
                )
                + "}"
            )
        if isinstance(value, (tuple, list)):
            return "[" + ",".join(canonical(item) for item in value) + "]"
        raise ValueError("definition_digest requires JSON values")

    return canonical(payload)


def definition_digest(payload: Mapping[str, object]) -> str:
    """Hash the canonical definition: the first 16 hex characters of its SHA-256."""
    return hashlib.sha256(canonical_definition(payload).encode("utf-8")).hexdigest()[:16]
