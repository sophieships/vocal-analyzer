"""Enrich the shared core's display rows with catalog and evidence metadata.

The web dashboard, HTML and Markdown reports, and JSON exporter all use
:func:`build_metric_displays`. The browser reads the same metadata from the
generated catalog when it presents saved readings.

The registry intentionally carries no coaching language. ``MetricDisplay`` is
purely a labeled value with optional gender classification and an explanatory
tooltip. Higher-level interpretation — the prose summary in
:func:`generate_summary` — is layered on top of these displays in
:mod:`vocal_analyzer.summaries.interpreter`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Final

from vocal_analyzer.models.profiles import VoiceGoalProfile, profile_for
from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.summaries.display_core import display_result
from vocal_analyzer.summaries.evidence_tiers import EVIDENCE_TIER_DEFINITIONS
from vocal_analyzer.summaries.evidence_tiers import EVIDENCE_TIERS as _DISPLAY_METRIC_EVIDENCE_TIERS
from vocal_analyzer.summaries.short_labels import metric_short_label
from vocal_analyzer.summaries.tooltips import TOOLTIPS


class MetricCategory(StrEnum):
    """Where a metric should appear in a typical dashboard layout.

    - PRIMARY: cues with a reference-band overlay (F0, formant-dispersion
      resonance proxy). Rendered as spectrum bars / gauges in the
      top-of-page summary. The overlays are reference bands, not
      classifications of the speaker.
    - COHERENCE: cross-metric descriptive cues (e.g. F0/spectral-tilt
      coherence). Rendered as a tile between PRIMARY and SECONDARY.
    - SECONDARY: descriptive scalar metrics (HNR, VTL, expressiveness, etc.).
      Rendered as a tile grid with hover tooltips.
    - DETAIL: low-level raw measurements (F1/F2/F3 medians, frame counts)
      typically rendered as a definition list at the bottom of a report.
    - WARNING: measurement caution strings surfaced from the analyzer.
    """

    PRIMARY = "primary"
    COHERENCE = "coherence"
    SECONDARY = "secondary"
    DETAIL = "detail"
    WARNING = "warning"


class MetricFamily(StrEnum):
    """The vocal dimension a metric belongs to.

    Families group the flat metric list into the patch-bays the redesigned
    surfaces render (see the prototypes). Each family declares a single
    *canonical default field* (``_FAMILY_DEFAULT_KEYS``); every surface shows
    that field by default, so cross-surface consistency is enforced here in the
    registry rather than by matching three frontend files. Users can customize
    away from the default per-surface, but the default is uniform.

    The values are the human labels the patch-bays use.
    """

    PITCH = "Pitch"
    RESONANCE = "Resonance"
    WEIGHT_QUALITY = "Weight & quality"
    SPECTRAL = "Spectral & sibilants"
    OTHER = "Other"


# Which family each registry key belongs to. Keys absent here resolve to
# ``MetricFamily.OTHER`` (duration, sample rate, frame counts, warnings).
_METRIC_FAMILIES: Final[dict[str, MetricFamily]] = {
    # Pitch
    "f0": MetricFamily.PITCH,
    "f0_tilt_coherence": MetricFamily.PITCH,
    "pitch_expressiveness": MetricFamily.PITCH,
    "f0_distribution": MetricFamily.PITCH,
    "pitch_range": MetricFamily.PITCH,
    "pitch_dynamism_quotient": MetricFamily.PITCH,
    "percentage_voiced": MetricFamily.PITCH,
    # Resonance defaults to formant dispersion. Apparent tract length shows it in cm.
    "formant_dispersion": MetricFamily.RESONANCE,
    "resonance_scale": MetricFamily.RESONANCE,
    "vtl_cm": MetricFamily.RESONANCE,
    "f1_median": MetricFamily.RESONANCE,
    "f2_median": MetricFamily.RESONANCE,
    "f3_median": MetricFamily.RESONANCE,
    "f4_median": MetricFamily.RESONANCE,
    "formant_ceiling_hz": MetricFamily.RESONANCE,
    "per_vowel_coverage": MetricFamily.RESONANCE,
    # Weight & quality
    "hnr_db": MetricFamily.WEIGHT_QUALITY,
    "cpps_db": MetricFamily.WEIGHT_QUALITY,
    "voice_quality": MetricFamily.WEIGHT_QUALITY,
    "voice_quality_perception": MetricFamily.WEIGHT_QUALITY,
    "jitter_local": MetricFamily.WEIGHT_QUALITY,
    "shimmer_local": MetricFamily.WEIGHT_QUALITY,
    # Spectral & sibilants
    "alpha_ratio": MetricFamily.SPECTRAL,
    "hammarberg_index": MetricFamily.SPECTRAL,
    "spectral_slope": MetricFamily.SPECTRAL,
    "sibilant_cog": MetricFamily.SPECTRAL,
    "sibilant_spread": MetricFamily.SPECTRAL,
    "sibilant_skewness": MetricFamily.SPECTRAL,
    "sibilant_kurtosis": MetricFamily.SPECTRAL,
}

# The one canonical default field per family. Resonance = formant_dispersion is
# LOCKED (docs/design/presentation-policy.md); the others are the lead readout for each
# patch-bay and are reversible if a surface needs a different default.
_FAMILY_DEFAULT_KEYS: Final[dict[MetricFamily, str]] = {
    MetricFamily.PITCH: "f0",
    MetricFamily.RESONANCE: "formant_dispersion",
    MetricFamily.WEIGHT_QUALITY: "hnr_db",
    MetricFamily.SPECTRAL: "sibilant_cog",
}

# Import-time guards: a default must be a real tagged key in its own family,
# and OTHER never declares a default. Catches a taxonomy typo at startup rather
# than silently making is_family_default always False for a family.
assert all(key in _METRIC_FAMILIES for key in _FAMILY_DEFAULT_KEYS.values())
assert all(_METRIC_FAMILIES[key] is family for family, key in _FAMILY_DEFAULT_KEYS.items())
assert MetricFamily.OTHER not in _FAMILY_DEFAULT_KEYS


def metric_family(metric_key: str) -> MetricFamily:
    """Return the family for a registry key (``OTHER`` if untagged)."""
    return _METRIC_FAMILIES.get(metric_key, MetricFamily.OTHER)


def is_family_default(metric_key: str) -> bool:
    """Whether ``metric_key`` is the canonical default for its own family."""
    return _FAMILY_DEFAULT_KEYS.get(metric_family(metric_key)) == metric_key


def known_metric_keys() -> tuple[str, ...]:
    """All registry keys tagged with a family — the legal field ids the UI
    catalog offers for field-bearing layout blocks (swap-field / add-block)."""
    return tuple(_METRIC_FAMILIES)


def catalog_metric_fields() -> list[dict[str, object]]:
    """Family-tagged field descriptors for the UI catalog (add/swap menus).

    Labels come from the per-result metric payloads the frontend already has;
    this exposes only the stable identity + family + canonical-default flag.
    """
    return [
        {
            "key": key,
            "family": family.value,
            "is_family_default": _FAMILY_DEFAULT_KEYS.get(family) == key,
        }
        for key, family in _METRIC_FAMILIES.items()
    ]


@dataclass(frozen=True)
class MetricDisplay:
    """A labeled, formatted metric ready to render in any output format.

    ``value`` is the underlying numeric value (or ``None`` for warnings and
    other text-only entries). ``formatted_value`` is the display text: the
    HTML and Markdown reports show it verbatim, so both carry the same
    decimal places, and the web studio shows it too except for plain Hz
    values, which it rounds to whole numbers.
    """

    key: str
    label: str
    category: MetricCategory
    value: float | None = None
    unit: str = ""
    formatted_value: str = ""
    classification: str = ""
    tooltip: str = ""
    # ``extras`` is a loose metadata bag consumed by renderers. Typed as
    # ``dict[str, object]`` rather than ``dict[str, str]`` so callers can
    # attach structured values (e.g. ``confidence_reasons: list[str]``)
    # alongside legacy string entries like ``variant``. Every renderer
    # that reads these keys is responsible for handling the value type
    # it expects.
    extras: dict[str, object] = field(default_factory=dict)
    # ``family`` and ``is_family_default`` are derived from ``key`` in
    # ``__post_init__`` (init=False), so they can never drift from the
    # registry taxonomy — a renderer grouping by family always agrees with
    # the canonical-default policy without callers having to set anything.
    family: MetricFamily = field(init=False, default=MetricFamily.OTHER)
    is_family_default: bool = field(init=False, default=False)
    # ``short_label`` is likewise derived from ``key`` so compact surfaces
    # (the Studio bay cells) and the full reports can never disagree about
    # which metric a label names. Falls back to the full ``label``.
    short_label: str = field(init=False, default="")

    def __post_init__(self) -> None:
        object.__setattr__(self, "family", metric_family(self.key))
        object.__setattr__(self, "is_family_default", is_family_default(self.key))
        object.__setattr__(self, "short_label", metric_short_label(self.key, fallback=self.label))


EVIDENCE_STATUS_SCHEMA_VERSION: Final = "metric-evidence-status-v1"
EVIDENCE_VALIDATION_BOUNDARY: Final = (
    "Evidence status for acoustic metrics and explicitly labeled PVQD "
    "voice-quality perception metrics only. These tiers do not claim perceived "
    "gender, listener-gender classification, clinical, or outcome validation."
)


def evidence_status_for_metric(metric_key: str) -> dict[str, str] | None:
    """Return display-facing evidence status for a metric registry key."""
    tier = _DISPLAY_METRIC_EVIDENCE_TIERS.get(metric_key)
    if tier is None:
        return None
    definition = EVIDENCE_TIER_DEFINITIONS[tier]
    return {
        "tier": tier,
        "label": definition["label"],
        "description": definition["description"],
    }


def _evidence_status_for_display(display: MetricDisplay) -> dict[str, str] | None:
    if display.value is None:
        return None
    model_status = display.extras.get("model_evidence_status")
    if display.key == "voice_quality_perception" and model_status in {
        "experimental",
        "descriptive",
    }:
        tier = "experimental" if model_status == "experimental" else "descriptive only"
        return {"tier": tier, **EVIDENCE_TIER_DEFINITIONS[tier]}
    return evidence_status_for_metric(display.key)


def build_evidence_status(displays: list[MetricDisplay]) -> dict[str, object]:
    """Build the per-result evidence-status summary exposed by the API."""
    metrics: list[dict[str, str]] = []
    counts: dict[str, int] = {tier: 0 for tier in EVIDENCE_TIER_DEFINITIONS}
    for display in displays:
        status = _evidence_status_for_display(display)
        if status is None:
            continue
        tier = status["tier"]
        counts[tier] += 1
        metrics.append(
            {
                "key": display.key,
                "label": display.label,
                **status,
            }
        )
    return {
        "schema_version": EVIDENCE_STATUS_SCHEMA_VERSION,
        "validation_boundary": EVIDENCE_VALIDATION_BOUNDARY,
        "tiers": EVIDENCE_TIER_DEFINITIONS,
        "counts": counts,
        "metrics": metrics,
    }


def build_evidence_status_catalog() -> dict[str, object]:
    """Return the static evidence-status catalog for API clients."""
    metrics = [
        {"key": key, **status}
        for key in sorted(_DISPLAY_METRIC_EVIDENCE_TIERS)
        if (status := evidence_status_for_metric(key)) is not None
    ]
    return {
        "schema_version": EVIDENCE_STATUS_SCHEMA_VERSION,
        "validation_boundary": EVIDENCE_VALIDATION_BOUNDARY,
        "tiers": EVIDENCE_TIER_DEFINITIONS,
        "metrics": metrics,
    }


def build_metric_displays(
    result: AnalysisResult,
    *,
    goal_profile: VoiceGoalProfile | None = None,
) -> list[MetricDisplay]:
    """Build the canonical list of displayable metrics for one analysis result.

    The order returned here is the order every renderer should use unless it
    explicitly filters by category. PRIMARY metrics come first, then
    SECONDARY tiles, then DETAIL rows, then any measurement warnings.

    ``goal_profile`` overrides the profile stored on ``result``; when omitted,
    ``result.goal_profile`` decides which reference bands and labels to apply.
    Profiles whose ``classify_metrics`` excludes a metric render that metric
    without a band classification (raw-value-only display).
    """
    profile = goal_profile if goal_profile is not None else profile_for(result.goal_profile)
    displays = []
    for row in display_result(result, profile, "metrics"):
        row["category"] = MetricCategory(row["category"])
        row["tooltip"] = TOOLTIPS[row["tooltip"]] if row["tooltip"] else ""
        displays.append(MetricDisplay(**row))
    return displays


def metrics_by_category(
    displays: list[MetricDisplay],
    category: MetricCategory,
) -> list[MetricDisplay]:
    """Filter a metric display list to a single category, preserving order."""
    return [m for m in displays if m.category is category]


def metric_display_to_dict(display: MetricDisplay) -> dict[str, object]:
    """Serialize for JSON transport."""
    extras = dict(display.extras)
    status = _evidence_status_for_display(display)
    if status is not None:
        extras["evidence_status"] = status
    return {
        "key": display.key,
        "label": display.label,
        "short_label": display.short_label,
        "category": display.category.value,
        "family": display.family.value,
        "is_family_default": display.is_family_default,
        "value": display.value,
        "unit": display.unit,
        "formatted_value": display.formatted_value,
        "classification": display.classification,
        "tooltip": display.tooltip,
        "extras": extras,
    }
