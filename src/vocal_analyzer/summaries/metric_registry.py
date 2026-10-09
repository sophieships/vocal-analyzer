"""Single source of truth for displayable acoustic metrics.

Every consumer that needs a list of "metrics to show the user" — the web
dashboard, the HTML report, the Markdown report, the JSON exporter — pulls
from :func:`build_metric_displays`. Adding a new metric here makes it appear
everywhere; changing a label or tooltip propagates everywhere.

The registry intentionally carries no coaching language. ``MetricDisplay`` is
purely a labeled value with optional gender classification and an explanatory
tooltip. Higher-level interpretation — the prose summary in
:func:`generate_summary` — is layered on top of these displays in
:mod:`vocal_analyzer.summaries.interpreter`.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Final

from vocal_analyzer.engine.constants import (
    HIGH_F0_SUPPRESSION_HZ,
    RECORDING_QUALITY_WARNING_OPENINGS,
)
from vocal_analyzer.models.profiles import (
    PITCH_METRIC,
    RESONANCE_METRIC,
    VoiceGoalProfile,
    get_profile,
)
from vocal_analyzer.models.results import AnalysisResult, MetricEvidence
from vocal_analyzer.summaries.evidence_tiers import EVIDENCE_TIERS as _DISPLAY_METRIC_EVIDENCE_TIERS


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
    # Resonance (formant_dispersion is the canonical default — see
    # docs/design/presentation-policy.md; VTL is the same information in cm;
    # F1-F4 are inputs).
    "formant_dispersion": MetricFamily.RESONANCE,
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
    "residual_h1_db": MetricFamily.WEIGHT_QUALITY,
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
    MetricFamily.SPECTRAL: "alpha_ratio",
}

# Import-time guards: a default must be a real tagged key in its own family,
# and OTHER never declares a default. Catches a taxonomy typo at startup rather
# than silently making is_family_default always False for a family.
assert all(key in _METRIC_FAMILIES for key in _FAMILY_DEFAULT_KEYS.values())
assert all(_METRIC_FAMILIES[key] is family for family, key in _FAMILY_DEFAULT_KEYS.items())
assert MetricFamily.OTHER not in _FAMILY_DEFAULT_KEYS


# Short display labels for compact surfaces (the Studio patch-bay cells render
# these uppercase). The full ``label`` stays canonical for reports and
# tooltips; keys absent here fall back to it. Keep entries terse enough that
# a bay cell never truncates ("Resonance Proxy (Formant D…" was the bug).
_SHORT_LABELS: Final[dict[str, str]] = {
    "f0": "Median F0",
    "f0_tilt_coherence": "F0 / tilt coherence",
    "pitch_expressiveness": "Expressiveness",
    "f0_distribution": "Distribution",
    "pitch_range": "Pitch range",
    "pitch_dynamism_quotient": "Dynamism (PDQ)",
    "percentage_voiced": "% Voiced",
    "formant_dispersion": "Formant dispersion",
    "vtl_cm": "Vocal tract length",
    "f1_median": "F1 median",
    "f2_median": "F2 median",
    "f3_median": "F3 median",
    "f4_median": "F4 median",
    "formant_ceiling_hz": "Formant ceiling",
    "per_vowel_coverage": "Per-vowel coverage",
    "hnr_db": "HNR · clarity",
    "cpps_db": "CPPS",
    "voice_quality": "Voice quality H1*",
    "voice_quality_perception": "PVQD perception",
    "jitter_local": "Jitter",
    "shimmer_local": "Shimmer",
    "alpha_ratio": "Alpha ratio",
    "hammarberg_index": "Hammarberg",
    "spectral_slope": "Spectral slope",
    "sibilant_cog": "Sibilant CoG",
    "sibilant_spread": "Sibilant spread",
    "sibilant_skewness": "Sibilant skewness",
    "sibilant_kurtosis": "Sibilant kurtosis",
    "speaker_similarity": "Speaker similarity",
    "num_voiced_frames": "Voiced frames",
    "duration_seconds": "Duration",
    "sample_rate": "Sample rate",
}


def metric_short_label(metric_key: str, fallback: str = "") -> str:
    """Return the compact display label for a registry key."""
    return _SHORT_LABELS.get(metric_key, fallback or metric_key)


def metric_family(metric_key: str) -> MetricFamily:
    """Return the family for a registry key (``OTHER`` if untagged)."""
    return _METRIC_FAMILIES.get(metric_key, MetricFamily.OTHER)


def family_default_key(family: MetricFamily) -> str | None:
    """Return the canonical default field key for a family, if any."""
    return _FAMILY_DEFAULT_KEYS.get(family)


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
    other text-only entries). ``formatted_value`` is what every renderer
    should display verbatim — keeping it on the registry guarantees the web
    dashboard, HTML report, and Markdown report all show the same number of
    decimal places for the same metric.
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
EVIDENCE_TIER_DEFINITIONS: Final[dict[str, dict[str, str]]] = {
    "externally anchored": {
        "label": "Externally anchored",
        "description": (
            "Selected acoustic pitch/formant checks against external or "
            "review-pinned references inside the gold-standard benchmark lane."
        ),
    },
    "continuity-tested": {
        "label": "Continuity-tested",
        "description": (
            "Tracked against blessed benchmark baselines to catch regression drift over time."
        ),
    },
    "descriptive only": {
        "label": "Descriptive only",
        "description": (
            "Reported as contextual acoustic data without an external anchor "
            "or continuity classification."
        ),
    },
    "experimental": {
        "label": "Experimental",
        "description": (
            "Available as an opt-in or early-stage tracking cue with narrower "
            "evidence than the acoustic baseline metrics."
        ),
    },
    "externally validated perception": {
        "label": "Externally validated perception",
        "description": (
            "Predicted human voice-quality ratings validated against PVQD "
            "CAPE-V listener/SLP ratings with held-out uncertainty."
        ),
    },
}

# Import-time guard: every short label
# must name a real display key — a typo'd key would silently fall back to the
# truncating full label, re-introducing the bug the map exists to fix.
assert set(_SHORT_LABELS) <= set(_DISPLAY_METRIC_EVIDENCE_TIERS), (
    "_SHORT_LABELS names keys outside the display registry: "
    f"{sorted(set(_SHORT_LABELS) - set(_DISPLAY_METRIC_EVIDENCE_TIERS))}"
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


# --- Tooltips -----------------------------------------------------------------
#
# Plain-language descriptions, intentionally short. The dashboard renders
# these as `[role=tooltip]` hovers; the HTML report can use them as `<title>`
# attributes. Avoid coaching language here — describe what the metric is, not
# what to do about it.

_TOOLTIPS: dict[str, str] = {
    "f0": (
        "Median fundamental frequency. One of the strongest acoustic "
        "correlates of gender perception, shown here as a descriptive cue "
        "rather than a verdict."
    ),
    "formant_dispersion": (
        "Whole-recording proxy for apparent vocal-tract size and resonance. "
        "Lower dispersion reflects a longer apparent vocal tract; higher "
        "dispersion reflects a shorter one. Useful for trend tracking, but "
        "less directly validated for perception than speaking F0."
    ),
    "pitch_expressiveness": (
        "Standard deviation of F0 in semitones. A measure of how much pitch "
        "varies during speech. Around 2-4 ST is typical for conversational "
        "speech."
    ),
    "pitch_range": (
        "Lowest and highest voiced F0 detected in the recording. Sensitive "
        "to occasional creak or falsetto frames; the F0 distribution tile "
        "gives a more stable view."
    ),
    "f0_distribution": (
        "5th percentile, median, and 95th percentile voiced F0, plus the "
        "interquartile range. More stable than raw min/max."
    ),
    "f0_tilt_coherence": (
        "How closely your median F0 percentile-position within the active "
        "profile's pitch band tracks your spectral-tilt percentile-position "
        "within the spectral-tilt band. Descriptive correlation cue, not a "
        "perception verdict."
    ),
    "pitch_dynamism_quotient": (
        "Pitch Dynamism Quotient (SD / mean). A scale-invariant measure "
        "of pitch variability shown as a descriptive cue."
    ),
    "percentage_voiced": (
        "Fraction of the recording that contained voiced speech. Long pauses "
        "or unvoiced sections lower this number."
    ),
    "vtl_cm": (
        "Estimated vocal tract length, derived from formant dispersion via "
        "Reby & McComb's regression method. Shown as a concrete way to "
        "track resonance changes."
    ),
    "hnr_db": (
        "Harmonics-to-noise ratio. Higher values mean a cleaner, more "
        "periodic signal; lower values mean more noise or roughness."
    ),
    "cpps_db": (
        "Cepstral peak prominence (smoothed). Measures vocal periodicity "
        "and clarity. Higher values indicate clearer, more periodic "
        "voicing. More robust to recording conditions than HNR."
    ),
    "alpha_ratio": (
        "Alpha ratio (LTAS). Mean energy 1-5 kHz minus mean energy "
        "50 Hz-1 kHz, in dB. Higher values indicate more high-frequency "
        "energy — often correlated with brighter, less breathy voice."
    ),
    "hammarberg_index": (
        "Hammarberg index (LTAS). Max level 0-2 kHz minus max level "
        "2-5 kHz, in dB. Higher values indicate stronger low-band energy "
        "relative to high-band."
    ),
    "spectral_slope": (
        "Spectral slope of the long-term average spectrum, dB per octave "
        "across 100 Hz-5 kHz. More-negative values indicate steeper "
        "roll-off at higher frequencies."
    ),
    "jitter_local": (
        "Praat local jitter. Cycle-to-cycle period perturbation reported "
        "as a descriptive percentage; it is sensitive to pitch tracking, "
        "noise, and recording conditions."
    ),
    "shimmer_local": (
        "Praat local shimmer. Cycle-to-cycle amplitude perturbation reported "
        "as a descriptive percentage; it is sensitive to pitch tracking, "
        "noise, and recording conditions."
    ),
    "sibilant_cog": (
        "Center of gravity for /s/-like high-frequency frication. Higher "
        "values indicate more high-frequency concentration; read it with the "
        "reported method because default heuristic detection and optional "
        "timing-gated detection carry different confidence."
    ),
    "sibilant_spread": (
        "Spectral spread around the sibilant center of gravity. "
        "Higher values indicate a broader frication spectrum."
    ),
    "sibilant_skewness": (
        "Spectral skewness of sibilant-like frication. Describes "
        "asymmetry of the detected frication spectrum."
    ),
    "sibilant_kurtosis": (
        "Spectral kurtosis of sibilant-like frication. Describes "
        "how peaked or flat the detected frication spectrum is."
    ),
    "voice_quality": (
        "Spectral-tilt-based voice-quality cue. Higher values often "
        "correspond to a breathier source. Shown as a descriptive cue, "
        "not overlaid on a reference band."
    ),
    "voice_quality_high_f0": (
        "Voice quality shown as a descriptive cue. At higher F0, this "
        "measure loses some gender-discrimination power."
    ),
    "voice_quality_perception": (
        "PVQD-validated model prediction of CAPE-V voice-quality ratings. "
        "Typical held-out error (MAE) on PVQD describes population performance, "
        "not a per-recording interval. This is "
        "not a perceived-gender score."
    ),
    "f1_median": "Median first-formant frequency across voiced frames.",
    "f2_median": "Median second-formant frequency across voiced frames.",
    "f3_median": "Median third-formant frequency across voiced frames.",
    "f4_median": "Median fourth-formant frequency across voiced frames.",
    "formant_ceiling_hz": (
        "Upper frequency limit used for formant tracking. Adapted to the speaker when possible."
    ),
    "num_voiced_frames": (
        "Number of analysis frames with detected voicing used for the "
        "whole-recording formant medians."
    ),
    "duration_seconds": "Total length of the audio file in seconds.",
    "sample_rate": "Sample rate of the audio file in Hz.",
    "per_vowel_coverage": (
        "Per-vowel coverage: number of detected vowel segments and vowel "
        "classes weighted into the per-vowel formant aggregate, with the "
        "mean stability score across segments."
    ),
    "speaker_similarity": (
        "Cosine similarity between this recording's speaker embedding and "
        "an enrolled reference you chose. Descriptive tracking cue only — "
        "not speaker verification, not a judgement of the voice, and not a "
        "substitute for acoustic measures."
    ),
}


# --- Voice-quality helpers ---------------------------------------------------
#
# Voice quality is the most variable secondary metric: depending on the
# recording, the active value can be H1*-A3*, corrected H1*-H2*, or raw
# H1-H2. We hide that complexity from renderers by collapsing it into a
# single MetricDisplay with the right label and value.

_VOICE_QUALITY_LABELS = {
    "residual_h1": "Residual H1*",
    "h1_a3": "H1*-A3*",
    "corrected_h1_h2": "Corrected H1*-H2*",
    "raw_h1_h2": "Raw H1-H2",
}


def _voice_quality_label(result: AnalysisResult) -> str:
    """Return the metric label for the active voice-quality measure."""
    vq = result.voice_quality
    if vq is None:
        return _VOICE_QUALITY_LABELS["raw_h1_h2"]
    if vq.preferred_metric is not None and vq.preferred_metric != "residual_h1":
        return _VOICE_QUALITY_LABELS[vq.preferred_metric]
    if vq.h1_a3_db is not None:
        return _VOICE_QUALITY_LABELS["h1_a3"]
    if vq.corrected_h1_h2_db is not None:
        return _VOICE_QUALITY_LABELS["corrected_h1_h2"]
    return _VOICE_QUALITY_LABELS["raw_h1_h2"]


def _voice_quality_value(result: AnalysisResult) -> float | None:
    """Return the preferred voice-quality value, or ``None`` if unavailable."""
    vq = result.voice_quality
    if vq is None:
        return None
    return vq.preferred_value()


# --- Evidence helpers --------------------------------------------------------
#
# Renderers pull confidence state off ``MetricDisplay.extras`` rather than
# chasing the raw ``result.metric_evidence`` dict, so all display-facing
# surfaces (web payload, CLI badges, HTML report) see the same view.


def _evidence_extras(
    evidence: MetricEvidence | None,
) -> dict[str, object]:
    """Return ``extras`` entries for one metric's confidence state.

    Returns an empty dict when ``evidence`` is ``None`` or at "high"
    confidence with no reasons — that keeps legacy renderers that only
    understand ``{"variant": ...}`` from seeing noise.
    """
    if evidence is None:
        return {}
    if evidence.confidence == "high" and not evidence.reasons:
        return {}
    return {
        "confidence": evidence.confidence,
        "confidence_reasons": list(evidence.reasons),
    }


# Display strings for the token reason codes emitted by
# ``_build_metric_evidence``. These are the same short phrases used in
# summary-suffix rendering and CLI badges so all surfaces agree on how a
# reason reads. New reason codes default to a readable slug; only
# override here when the default is awkward.
_REASON_DISPLAY: dict[str, str] = {
    "low_snr": "low SNR",
    "high_f0_burg_instability": "high F0 above 200 Hz",
    "source_filter_coupling": "F0 close to F1",
    "sample_rate_below_16khz": "sample rate below 16 kHz",
    "insufficient_usable_formants": "fewer than 3 usable formants",
    "high_f0_suppression": "high F0 above the suppression threshold",
    "correction_failed": "H1-H2 correction fell back",
    "voice_quality_extraction_failed": "voice-quality extraction failed",
    "model_not_installed": "not part of the browser version yet",
    "incompatible_model": "model needs retraining for the current voice-quality methods",
}


def render_reasons(reasons: Sequence[str]) -> str:
    """Render reason token codes as a comma-separated display string."""
    return ", ".join(_REASON_DISPLAY.get(reason, reason.replace("_", " ")) for reason in reasons)


# Speaker-similarity reasons that the report shows in place of a value. The
# browser build ships without the speaker model (#633), so its reports say so.
# Every other reason stays in ``metric_evidence`` only.
_SHOWN_SPEAKER_REASONS: Final = frozenset({"model_not_installed"})

# PVQD perception reasons shown in place of a value. The shipped model was
# trained on the version-1 voice-quality methods, so it refuses every analysis
# made with the current methods until it is retrained. Every other reason stays
# in ``metric_evidence`` only.
_SHOWN_PERCEPTION_REASONS: Final = frozenset({"incompatible_model"})


def _recording_quality_reason(warning: str) -> str | None:
    """Return the reason code of a recording-quality warning, or ``None``.

    Recording-quality warnings (noise, low sample rate, clipping, high pitch
    for resonance) change how a user should read the numbers, so their rows
    carry ``extras["reason"]`` and Studio shows them. Other warnings carry none.
    """
    for reason, opening in RECORDING_QUALITY_WARNING_OPENINGS.items():
        if warning.startswith(opening):
            return reason
    return None


# --- Builder -----------------------------------------------------------------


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
    profile = goal_profile if goal_profile is not None else get_profile(result.goal_profile)
    displays: list[MetricDisplay] = []

    # ── PRIMARY ────────────────────────────────────────────────────────────
    pitch_bands = profile.metric_targets[PITCH_METRIC]
    pitch_class = (
        pitch_bands.classify(result.pitch.median)
        if PITCH_METRIC in profile.classify_metrics
        else ""
    )
    displays.append(
        MetricDisplay(
            key="f0",
            label="Fundamental Frequency (F0)",
            category=MetricCategory.PRIMARY,
            value=result.pitch.median,
            unit="Hz",
            formatted_value=f"{result.pitch.median:.1f} Hz",
            classification=pitch_class,
            tooltip=_TOOLTIPS["f0"],
            extras={
                **_evidence_extras(result.metric_evidence.get("pitch")),
                "target_state": profile.target_state(PITCH_METRIC, result.pitch.median),
                "target_direction": profile.target_directions.get(PITCH_METRIC),
            },
        )
    )

    whole = result.formants.whole_recording
    if whole is not None and whole.formant_dispersion_hz is not None:
        resonance_bands = profile.metric_targets[RESONANCE_METRIC]
        dispersion_class = (
            resonance_bands.classify(whole.formant_dispersion_hz)
            if RESONANCE_METRIC in profile.classify_metrics
            else ""
        )
        displays.append(
            MetricDisplay(
                key="formant_dispersion",
                label="Resonance Proxy (Formant Dispersion)",
                category=MetricCategory.PRIMARY,
                value=whole.formant_dispersion_hz,
                unit="Hz",
                formatted_value=f"{whole.formant_dispersion_hz:.1f} Hz",
                classification=dispersion_class,
                tooltip=_TOOLTIPS["formant_dispersion"],
                extras={
                    **_evidence_extras(result.metric_evidence.get("resonance")),
                    "target_state": profile.target_state(
                        RESONANCE_METRIC, whole.formant_dispersion_hz
                    ),
                    "target_direction": profile.target_directions.get(RESONANCE_METRIC),
                },
            )
        )

    # ── COHERENCE ──────────────────────────────────────────────────────────
    if result.f0_tilt_coherence is not None:
        coherence = result.f0_tilt_coherence
        displays.append(
            MetricDisplay(
                key="f0_tilt_coherence",
                label="F0 / Spectral-Tilt Coherence",
                category=MetricCategory.COHERENCE,
                value=coherence.score,
                unit="",
                formatted_value=f"{coherence.classification} ({coherence.score:.2f})",
                classification=coherence.classification,
                tooltip=_TOOLTIPS["f0_tilt_coherence"],
                extras=_evidence_extras(result.metric_evidence.get("f0_tilt_coherence")),
            )
        )

    # ── SECONDARY ──────────────────────────────────────────────────────────
    if result.pitch.std_dev_semitones is not None:
        displays.append(
            MetricDisplay(
                key="pitch_expressiveness",
                label="Pitch Expressiveness",
                category=MetricCategory.SECONDARY,
                value=result.pitch.std_dev_semitones,
                unit="ST",
                formatted_value=f"{result.pitch.std_dev_semitones:.1f} ST",
                tooltip=_TOOLTIPS["pitch_expressiveness"],
            )
        )

    # F0 distribution summary (p5 / median / p95 + IQR). Added ahead of
    # pitch_range so the more stable distribution view is the primary
    # spread cue when it's available; raw pitch_range is kept as a
    # secondary detail and moved to DETAIL when the percentile fields
    # are present.
    has_percentile_stats = result.pitch.p5_hz is not None and result.pitch.p95_hz is not None
    if has_percentile_stats:
        iqr_part = f" (IQR {result.pitch.iqr_hz:.0f} Hz)" if result.pitch.iqr_hz is not None else ""
        # Structured percentiles ride along in extras so compact surfaces
        # (the Studio bay cell) can lay the numbers out without re-parsing
        # the formatted string.
        distribution_extras: dict[str, object] = {
            "p5_hz": result.pitch.p5_hz,
            "p95_hz": result.pitch.p95_hz,
        }
        if result.pitch.iqr_hz is not None:
            distribution_extras["iqr_hz"] = result.pitch.iqr_hz
        displays.append(
            MetricDisplay(
                key="f0_distribution",
                label="F0 Distribution",
                category=MetricCategory.SECONDARY,
                value=result.pitch.median,
                unit="Hz",
                formatted_value=(
                    f"{result.pitch.p5_hz:.0f} / "
                    f"{result.pitch.median:.0f} / "
                    f"{result.pitch.p95_hz:.0f} Hz"
                    f"{iqr_part}"
                ),
                tooltip=_TOOLTIPS["f0_distribution"],
                extras=distribution_extras,
            )
        )

    displays.append(
        MetricDisplay(
            key="pitch_range",
            label="Pitch Range",
            category=(MetricCategory.DETAIL if has_percentile_stats else MetricCategory.SECONDARY),
            value=result.pitch.range,
            unit="Hz",
            formatted_value=f"{result.pitch.min:.0f}-{result.pitch.max:.0f} Hz",
            tooltip=_TOOLTIPS["pitch_range"],
        )
    )

    if result.pitch.pitch_dynamism_quotient is not None:
        displays.append(
            MetricDisplay(
                key="pitch_dynamism_quotient",
                label="Pitch Dynamism Quotient",
                category=MetricCategory.SECONDARY,
                value=result.pitch.pitch_dynamism_quotient,
                unit="",
                formatted_value=f"{result.pitch.pitch_dynamism_quotient:.3f}",
                tooltip=_TOOLTIPS["pitch_dynamism_quotient"],
            )
        )

    displays.append(
        MetricDisplay(
            key="percentage_voiced",
            label="% Voiced",
            category=MetricCategory.SECONDARY,
            value=result.pitch.percentage_voiced,
            unit="%",
            formatted_value=f"{result.pitch.percentage_voiced * 100:.0f}%",
            tooltip=_TOOLTIPS["percentage_voiced"],
        )
    )

    if whole is not None and whole.vtl_cm is not None:
        displays.append(
            MetricDisplay(
                key="vtl_cm",
                label="Vocal Tract Length",
                category=MetricCategory.SECONDARY,
                value=whole.vtl_cm,
                unit="cm",
                formatted_value=f"{whole.vtl_cm:.2f} cm",
                tooltip=_TOOLTIPS["vtl_cm"],
            )
        )

    displays.append(
        MetricDisplay(
            key="hnr_db",
            label="HNR (Voice Clarity)",
            category=MetricCategory.SECONDARY,
            value=result.harmonicity.mean_hnr_db,
            unit="dB",
            formatted_value=(
                f"{result.harmonicity.mean_hnr_db:.1f} dB"
                if result.harmonicity.mean_hnr_db is not None
                else "unavailable"
            ),
            extras=_evidence_extras(result.metric_evidence.get("harmonicity")),
            tooltip=_TOOLTIPS["hnr_db"],
        )
    )

    voice_quality_value = _voice_quality_value(result)
    if voice_quality_value is not None:
        vq_label = _voice_quality_label(result)
        tooltip = (
            _TOOLTIPS["voice_quality_high_f0"]
            if result.pitch.median > HIGH_F0_SUPPRESSION_HZ
            else _TOOLTIPS["voice_quality"]
        )
        vq_extras: dict[str, object] = {"variant": vq_label}
        vq_extras.update(_evidence_extras(result.metric_evidence.get("voice_quality")))
        displays.append(
            MetricDisplay(
                key="voice_quality",
                label=f"Voice Quality ({vq_label})",
                category=MetricCategory.SECONDARY,
                value=voice_quality_value,
                unit="dB",
                formatted_value=f"{voice_quality_value:.1f} dB",
                tooltip=tooltip,
                extras=vq_extras,
            )
        )

    if result.voice_quality is not None and result.voice_quality.residual_h1_db is not None:
        displays.append(
            MetricDisplay(
                key="residual_h1_db",
                label="Residual H1* (experimental)",
                category=MetricCategory.DETAIL,
                value=result.voice_quality.residual_h1_db,
                unit="dB",
                formatted_value=f"{result.voice_quality.residual_h1_db:.1f} dB",
                tooltip="Experimental within-recording residual; not a voice-quality level.",
            )
        )

    perception_evidence = result.metric_evidence.get("voice_quality_perception")
    if result.voice_quality_perception is not None:
        perception = result.voice_quality_perception
        displays.append(
            MetricDisplay(
                key="voice_quality_perception",
                label="Voice-quality perception (PVQD)",
                category=MetricCategory.SECONDARY,
                value=perception.severity,
                unit="CAPE-V VAS",
                formatted_value=(
                    f"{perception.severity:.1f} / 100; typical held-out error (MAE) on PVQD: "
                    f"{perception.uncertainty_mae:.1f}"
                ),
                tooltip=_TOOLTIPS["voice_quality_perception"],
                extras={
                    "model_name": perception.model_name,
                    "model_version": perception.model_version,
                    "model_evidence_status": perception.evidence_status,
                    "severity": perception.severity,
                    "roughness": perception.roughness,
                    "breathiness": perception.breathiness,
                    "strain": perception.strain,
                    "uncertainty_mae": perception.uncertainty_mae,
                    "validation_boundary": (
                        "PVQD CAPE-V voice-quality ratings only; not perceived "
                        "gender, clinical diagnosis, or treatment outcome validation."
                    ),
                },
            )
        )
    elif perception_evidence is not None and _SHOWN_PERCEPTION_REASONS.intersection(
        perception_evidence.reasons
    ):
        displays.append(
            MetricDisplay(
                key="voice_quality_perception",
                label="Voice-quality perception (PVQD)",
                category=MetricCategory.SECONDARY,
                value=None,
                unit="CAPE-V VAS",
                formatted_value="",
                tooltip=_TOOLTIPS["voice_quality_perception"],
                extras={
                    **_evidence_extras(perception_evidence),
                    "unavailable_note": render_reasons(perception_evidence.reasons),
                },
            )
        )

    if result.voice_quality is not None and result.voice_quality.cpps_db is not None:
        displays.append(
            MetricDisplay(
                key="cpps_db",
                label="CPPS (Vocal Clarity)",
                category=MetricCategory.SECONDARY,
                value=result.voice_quality.cpps_db,
                unit="dB",
                formatted_value=f"{result.voice_quality.cpps_db:.1f} dB",
                tooltip=_TOOLTIPS["cpps_db"],
            )
        )

    # LTAS tiles deliberately omit ``extras=_evidence_extras(...)``: the
    # voice_quality confidence reasons (high_f0_suppression,
    # correction_failed) describe H1-H2 / CPPS extraction quality and are
    # not informative about LTAS-band readability. Mirrors the CPPS tile.
    if result.voice_quality is not None and result.voice_quality.alpha_ratio_db is not None:
        displays.append(
            MetricDisplay(
                key="alpha_ratio",
                label="Alpha Ratio (LTAS)",
                category=MetricCategory.SECONDARY,
                value=result.voice_quality.alpha_ratio_db,
                unit="dB",
                formatted_value=f"{result.voice_quality.alpha_ratio_db:.1f} dB",
                tooltip=_TOOLTIPS["alpha_ratio"],
            )
        )

    if result.voice_quality is not None and result.voice_quality.hammarberg_index_db is not None:
        displays.append(
            MetricDisplay(
                key="hammarberg_index",
                label="Hammarberg Index",
                category=MetricCategory.SECONDARY,
                value=result.voice_quality.hammarberg_index_db,
                unit="dB",
                formatted_value=f"{result.voice_quality.hammarberg_index_db:.1f} dB",
                tooltip=_TOOLTIPS["hammarberg_index"],
            )
        )

    if (
        result.voice_quality is not None
        and result.voice_quality.spectral_slope_db_per_oct is not None
    ):
        slope = result.voice_quality.spectral_slope_db_per_oct
        displays.append(
            MetricDisplay(
                key="spectral_slope",
                label="Spectral Slope",
                category=MetricCategory.SECONDARY,
                value=slope,
                unit="dB/oct",
                formatted_value=f"{slope:.1f} dB/oct",
                tooltip=_TOOLTIPS["spectral_slope"],
            )
        )

    if result.voice_quality is not None and result.voice_quality.jitter_local_percent is not None:
        jitter = result.voice_quality.jitter_local_percent
        displays.append(
            MetricDisplay(
                key="jitter_local",
                label="Local Jitter",
                category=MetricCategory.SECONDARY,
                value=jitter,
                unit="%",
                formatted_value=f"{jitter:.3f}%",
                tooltip=_TOOLTIPS["jitter_local"],
            )
        )

    if result.voice_quality is not None and result.voice_quality.shimmer_local_percent is not None:
        shimmer = result.voice_quality.shimmer_local_percent
        displays.append(
            MetricDisplay(
                key="shimmer_local",
                label="Local Shimmer",
                category=MetricCategory.SECONDARY,
                value=shimmer,
                unit="%",
                formatted_value=f"{shimmer:.3f}%",
                tooltip=_TOOLTIPS["shimmer_local"],
            )
        )

    if result.sibilants is not None:
        sibilants = result.sibilants
        extras: dict[str, object] = {
            "method": sibilants.method,
            "segment_count": sibilants.segment_count,
            "total_duration_s": sibilants.total_duration_s,
        }
        extras.update(_evidence_extras(result.metric_evidence.get("sibilants")))
        displays.append(
            MetricDisplay(
                key="sibilant_cog",
                label="Sibilant-Like Fricative CoG",
                category=MetricCategory.SECONDARY,
                value=sibilants.center_of_gravity_hz,
                unit="Hz",
                formatted_value=f"{sibilants.center_of_gravity_hz:.0f} Hz",
                tooltip=_TOOLTIPS["sibilant_cog"],
                extras=extras,
            )
        )
        displays.append(
            MetricDisplay(
                key="sibilant_spread",
                label="Sibilant spectral spread",
                category=MetricCategory.DETAIL,
                value=sibilants.spread_hz,
                unit="Hz",
                formatted_value=f"{sibilants.spread_hz:.0f} Hz",
                tooltip=_TOOLTIPS["sibilant_spread"],
            )
        )
        displays.append(
            MetricDisplay(
                key="sibilant_skewness",
                label="Sibilant spectral skewness",
                category=MetricCategory.DETAIL,
                value=sibilants.skewness,
                unit="",
                formatted_value=f"{sibilants.skewness:.3f}",
                tooltip=_TOOLTIPS["sibilant_skewness"],
            )
        )
        displays.append(
            MetricDisplay(
                key="sibilant_kurtosis",
                label="Sibilant spectral kurtosis",
                category=MetricCategory.DETAIL,
                value=sibilants.kurtosis,
                unit="",
                formatted_value=f"{sibilants.kurtosis:.3f}",
                tooltip=_TOOLTIPS["sibilant_kurtosis"],
            )
        )

    speaker_evidence = result.metric_evidence.get("speaker_similarity")
    if result.speaker_similarity is not None:
        ss = result.speaker_similarity
        ss_extras: dict[str, object] = {
            "reference_name": ss.reference_name,
            "embedding_model_name": ss.embedding_model_name,
            "embedding_model_version": ss.embedding_model_version,
            "reference_model_name": ss.reference_model_name,
            "reference_model_version": ss.reference_model_version,
        }
        ss_extras.update(_evidence_extras(speaker_evidence))
        displays.append(
            MetricDisplay(
                key="speaker_similarity",
                label="Speaker Similarity (cosine, vs enrolled reference)",
                category=MetricCategory.SECONDARY,
                value=ss.cosine_similarity,
                unit="",
                formatted_value=f"{ss.cosine_similarity:.3f}",
                tooltip=_TOOLTIPS["speaker_similarity"],
                extras=ss_extras,
            )
        )
    elif speaker_evidence is not None and _SHOWN_SPEAKER_REASONS.intersection(
        speaker_evidence.reasons
    ):
        displays.append(
            MetricDisplay(
                key="speaker_similarity",
                label="Speaker Similarity (cosine, vs enrolled reference)",
                category=MetricCategory.SECONDARY,
                value=None,
                unit="",
                formatted_value="",
                tooltip=_TOOLTIPS["speaker_similarity"],
                extras={
                    **_evidence_extras(speaker_evidence),
                    "unavailable_note": render_reasons(speaker_evidence.reasons),
                },
            )
        )

    # ── DETAIL ─────────────────────────────────────────────────────────────
    if whole is not None:
        displays.append(
            MetricDisplay(
                key="f1_median",
                label="F1 median",
                category=MetricCategory.DETAIL,
                value=whole.f1_median,
                unit="Hz",
                formatted_value=f"{whole.f1_median:.1f} Hz",
                tooltip=_TOOLTIPS["f1_median"],
            )
        )
        displays.append(
            MetricDisplay(
                key="f2_median",
                label="F2 median",
                category=MetricCategory.DETAIL,
                value=whole.f2_median,
                unit="Hz",
                formatted_value=f"{whole.f2_median:.1f} Hz",
                tooltip=_TOOLTIPS["f2_median"],
            )
        )
        if whole.f3_median is not None:
            displays.append(
                MetricDisplay(
                    key="f3_median",
                    label="F3 median",
                    category=MetricCategory.DETAIL,
                    value=whole.f3_median,
                    unit="Hz",
                    formatted_value=f"{whole.f3_median:.1f} Hz",
                    tooltip=_TOOLTIPS["f3_median"],
                )
            )
        if whole.f4_median is not None:
            displays.append(
                MetricDisplay(
                    key="f4_median",
                    label="F4 median",
                    category=MetricCategory.DETAIL,
                    value=whole.f4_median,
                    unit="Hz",
                    formatted_value=f"{whole.f4_median:.1f} Hz",
                    tooltip=_TOOLTIPS["f4_median"],
                )
            )
        if whole.formant_ceiling_hz is not None:
            displays.append(
                MetricDisplay(
                    key="formant_ceiling_hz",
                    label="Formant ceiling",
                    category=MetricCategory.DETAIL,
                    value=whole.formant_ceiling_hz,
                    unit="Hz",
                    formatted_value=f"{whole.formant_ceiling_hz:.0f} Hz",
                    tooltip=_TOOLTIPS["formant_ceiling_hz"],
                )
            )
        displays.append(
            MetricDisplay(
                key="num_voiced_frames",
                label="Voiced frames",
                category=MetricCategory.DETAIL,
                value=float(whole.num_voiced_frames),
                unit="",
                formatted_value=str(whole.num_voiced_frames),
                tooltip=_TOOLTIPS["num_voiced_frames"],
            )
        )

    per_vowel = result.formants.per_vowel
    if per_vowel is not None and per_vowel.evidence is not None:
        ev = per_vowel.evidence
        stability_part = (
            f", stability {ev.mean_stability:.2f}" if ev.mean_stability is not None else ""
        )
        pv_extras: dict[str, object] = {
            "segment_count": ev.segment_count,
            "vowel_class_count": ev.vowel_class_count,
            "language_model": ev.language_model,
        }
        if ev.mean_stability is not None:
            pv_extras["mean_stability"] = ev.mean_stability
        if ev.vowel_class_count < 3 and result.audio_info.duration_seconds >= 3.0:
            pv_extras["narrow_coverage"] = True
        displays.append(
            MetricDisplay(
                key="per_vowel_coverage",
                label="Per-vowel coverage",
                category=MetricCategory.DETAIL,
                value=float(ev.segment_count),
                unit="",
                formatted_value=(
                    f"{ev.segment_count} segment"
                    f"{'s' if ev.segment_count != 1 else ''} / "
                    f"{ev.vowel_class_count} class"
                    f"{'es' if ev.vowel_class_count != 1 else ''}"
                    f"{stability_part}"
                ),
                tooltip=_TOOLTIPS["per_vowel_coverage"],
                extras=pv_extras,
            )
        )

    displays.append(
        MetricDisplay(
            key="duration_seconds",
            label="Duration",
            category=MetricCategory.DETAIL,
            value=result.audio_info.duration_seconds,
            unit="s",
            formatted_value=f"{result.audio_info.duration_seconds:.1f} s",
            tooltip=_TOOLTIPS["duration_seconds"],
        )
    )

    displays.append(
        MetricDisplay(
            key="sample_rate",
            label="Sample rate",
            category=MetricCategory.DETAIL,
            value=float(result.audio_info.sample_rate),
            unit="Hz",
            formatted_value=f"{result.audio_info.sample_rate} Hz",
            tooltip=_TOOLTIPS["sample_rate"],
        )
    )

    # ── WARNINGS ───────────────────────────────────────────────────────────
    for index, warning in enumerate(result.measurement_warnings):
        reason = _recording_quality_reason(warning)
        displays.append(
            MetricDisplay(
                key=f"warning_{index}",
                label="Measurement warning",
                category=MetricCategory.WARNING,
                value=None,
                unit="",
                formatted_value=warning,
                tooltip="",
                extras={"reason": reason} if reason is not None else {},
            )
        )

    return displays


def metrics_by_category(
    displays: list[MetricDisplay],
    category: MetricCategory,
) -> list[MetricDisplay]:
    """Filter a metric display list to a single category, preserving order."""
    return [m for m in displays if m.category is category]


def metric_display_to_dict(display: MetricDisplay) -> dict:
    """Serialize one MetricDisplay for JSON transport."""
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
