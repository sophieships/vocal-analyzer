"""Canonical evidence tiers shared by display, benchmark reports and docs.

Jitter/shimmer have frozen independent openSMILE eGeMAPSv02 comparator
exports for synthetic gold-standard rows (cross-tool acoustic agreement only).
CPPS has blessed continuity rows and seeded-noise direction checks; its frozen
comparator is analyzer-derived, so it is NOT an independent external anchor.
F1/F2/F3 have known-resonance synthetic checks; reviewed SpAA medians alone are
reproducibility references, not independent measurements. PVQD perception is
PVQD-internal speaker-grouped held-out evidence, not cross-corpus validation.
"""

# What each tier means, in the words the explain sheet and the user guide show a learner.
# The guide renders each description as ``{{ evidence_<tier with underscores> }}``.
EVIDENCE_TIER_DEFINITIONS: dict[str, dict[str, str]] = {
    "externally anchored": {
        "label": "Externally anchored",
        "description": "Compared with reference measurements from outside the project.",
    },
    "continuity-tested": {
        "label": "Continuity-tested",
        "description": (
            "Compared with the project's own saved benchmark results, so a software "
            "update can't change it without notice."
        ),
    },
    "descriptive only": {
        "label": "Descriptive only",
        "description": (
            "Reported for context. It isn't compared with outside reference measurements "
            "or with the project's saved benchmark results."
        ),
    },
    "experimental": {
        "label": "Experimental",
        "description": "An early-stage measurement with less evidence behind it.",
    },
    "externally validated perception": {
        "label": "Externally validated perception",
        "description": (
            "A predicted listener rating, checked against expert ratings of recorded voices."
        ),
    },
}


EVIDENCE_TIERS: dict[str, str] = {
    "f0": "externally anchored",
    "f1_median": "externally anchored",
    "f2_median": "externally anchored",
    "f3_median": "externally anchored",
    "formant_dispersion": "continuity-tested",
    "pitch_expressiveness": "continuity-tested",
    "pitch_range": "continuity-tested",
    "percentage_voiced": "continuity-tested",
    "vtl_cm": "continuity-tested",
    "hnr_db": "continuity-tested",
    "voice_quality": "continuity-tested",
    "voice_quality_perception": "externally validated perception",
    "cpps_db": "continuity-tested",
    "sibilant_cog": "continuity-tested",
    "sibilant_spread": "continuity-tested",
    "sibilant_skewness": "continuity-tested",
    "sibilant_kurtosis": "continuity-tested",
    "f4_median": "continuity-tested",
    "formant_ceiling_hz": "continuity-tested",
    "f0_distribution": "descriptive only",
    "f0_tilt_coherence": "descriptive only",
    "pitch_dynamism_quotient": "descriptive only",
    "alpha_ratio": "descriptive only",
    "hammarberg_index": "descriptive only",
    "spectral_slope": "descriptive only",
    "jitter_local": "externally anchored",
    "shimmer_local": "externally anchored",
    "num_voiced_frames": "descriptive only",
    "per_vowel_coverage": "descriptive only",
    "duration_seconds": "descriptive only",
    "sample_rate": "descriptive only",
    "speaker_similarity": "experimental",
    "per_vowel_formants": "continuity-tested",
    "intensity": "continuity-tested",
    "resonance_f1_f3": "experimental",
    "resonance_scale": "experimental",
}

DISPLAY_METRIC_PATHS: dict[str, tuple[str, ...]] = {
    "f0": ("pitch.median", "pitch.mean", "pitch.min", "pitch.max"),
    "formant_dispersion": ("formants.formant_dispersion_hz",),
    "pitch_expressiveness": ("pitch.std_dev_semitones", "pitch.std_dev"),
    "pitch_range": ("pitch.range",),
    "percentage_voiced": ("pitch.percentage_voiced",),
    "vtl_cm": ("formants.vtl_cm",),
    "hnr_db": ("harmonicity.mean_hnr_db",),
    "voice_quality": (
        "voice_quality.h1_a3_db",
        "voice_quality.raw_h1_h2_db",
        "voice_quality.corrected_h1_h2_db",
    ),
    "voice_quality_perception": (
        "voice_quality_perception.severity",
        "voice_quality_perception.roughness",
        "voice_quality_perception.breathiness",
        "voice_quality_perception.strain",
    ),
    "cpps_db": ("voice_quality.cpps_db",),
    "sibilant_cog": ("sibilants.center_of_gravity_hz",),
    "sibilant_spread": ("sibilants.spread_hz",),
    "sibilant_skewness": ("sibilants.skewness",),
    "sibilant_kurtosis": ("sibilants.kurtosis",),
    "formant_ceiling_hz": ("formants.formant_ceiling_hz",),
    "f0_distribution": ("pitch.p5_hz", "pitch.p95_hz", "pitch.iqr_hz"),
    "f0_tilt_coherence": ("f0_tilt_coherence.coherence",),
    "pitch_dynamism_quotient": ("pitch.pitch_dynamism_quotient",),
    "alpha_ratio": ("voice_quality.alpha_ratio_db",),
    "hammarberg_index": ("voice_quality.hammarberg_index_db",),
    "spectral_slope": ("voice_quality.spectral_slope_db_per_oct",),
    "jitter_local": ("voice_quality.jitter_local_percent",),
    "shimmer_local": ("voice_quality.shimmer_local_percent",),
    "num_voiced_frames": ("formants.num_voiced_frames",),
    "per_vowel_coverage": ("formants.per_vowel.coverage",),
    "duration_seconds": ("audio_info.duration_seconds",),
    "sample_rate": ("audio_info.sample_rate",),
    "speaker_similarity": ("speaker_similarity.score",),
    "f1_median": ("formants.f1_median",),
    "f2_median": ("formants.f2_median",),
    "f3_median": ("formants.f3_median",),
    "f4_median": ("formants.f4_median",),
    "per_vowel_formants": (
        "formants.per_vowel.aggregate.f1_median",
        "formants.per_vowel.aggregate.f2_median",
        "formants.per_vowel.aggregate.f3_median",
    ),
    "intensity": ("intensity.mean_db",),
    # Practice's live F1-F3 estimate, which no benchmarked report field holds.
    "resonance_f1_f3": (),
    "resonance_scale": ("resonance_scale.scale",),
}

PATH_EVIDENCE_TIERS = {
    path: EVIDENCE_TIERS[key] for key, paths in DISPLAY_METRIC_PATHS.items() for path in paths
}


def evidence_tier_for_path(path: str) -> str:
    """Unknown numeric fields stay descriptive; observed values never promote tiers."""
    if path.startswith("formants.whole_recording."):
        path = path.replace("formants.whole_recording.", "formants.", 1)
    return PATH_EVIDENCE_TIERS.get(path, "descriptive only")
