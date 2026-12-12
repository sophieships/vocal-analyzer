"""Measurement definitions, independent of the serialized storage schema."""


# Flat F1-F3 aliases can represent either aggregate. Reserve distinct versions across
# both modes and settings, including the earlier branch-specific stamps through 12.
def _formant_methods(*, search: bool) -> dict[str, str]:
    whole, aggregate = ("14", "16") if search else ("13", "15")
    f4, dispersion = ("8", "9") if search else ("7", "8")
    detail, evidence = ("7", "9") if search else ("6", "8")
    corrected, coherence = ("8", "7") if search else ("7", "6")
    return {
        **{
            f"{prefix}.{field}": version
            for prefix in ("formants", "formants.whole_recording")
            for field, version in (
                ("f1_median", whole),
                ("f2_median", whole),
                ("f3_median", whole),
                ("f4_median", f4),
                ("formant_ceiling_hz", detail),
                ("formant_dispersion_hz", dispersion),
                ("vtl_cm", dispersion),
            )
        },
        "formants.per_vowel.formant_ceiling_hz": detail,
        **{f"formants.per_vowel.aggregate.f{i}_median": aggregate for i in (1, 2, 3)},
        **{
            f"formants.per_vowel.evidence.{field}": evidence
            for field in ("segment_count", "vowel_class_count", "mean_stability")
        },
        **{
            f"formants.per_vowel.vowel_segments.{field}": detail
            for field in (
                "start_time",
                "end_time",
                "duration",
                "f1",
                "f2",
                "f3",
                "stability_score",
                "vowel_class",
            )
        },
        **{
            f"formants.per_vowel.vowel_summaries.{field}": detail
            for field in (
                "vowel_class",
                "count",
                "f1_median",
                "f2_median",
                "f3_median",
                "f1_std",
                "f2_std",
            )
        },
        "corrected_h1_h2_db": corrected,
        "h1_a3_db": corrected,
        "f0_tilt_coherence.score": coherence,
        "f0_tilt_coherence.classification": coherence,
    }


ANALYSIS_METHOD_VERSIONS: dict[str, str] = {
    "pitch.mean": "2",
    "pitch.median": "2",
    "pitch.min": "2",
    "pitch.max": "2",
    "pitch.std_dev": "2",
    "pitch.percentage_voiced": "2",
    "pitch.std_dev_semitones": "2",
    "pitch.effective_floor_hz": "2",
    "pitch.effective_ceiling_hz": "2",
    "pitch.p5_hz": "2",
    "pitch.p25_hz": "2",
    "pitch.p75_hz": "2",
    "pitch.p95_hz": "2",
    "pitch.iqr_hz": "2",
    "pitch.pitch_dynamism_quotient": "2",
    "pitch.range": "3",
    "center_of_gravity_hz": "5",
    "spread_hz": "5",
    "skewness": "5",
    "kurtosis": "5",
    "sibilants.segment_count": "2",
    "sibilants.total_duration_s": "2",
    "sibilants.wide_band.center_of_gravity_hz": "2",
    "sibilants.wide_band.spread_hz": "2",
    "sibilants.wide_band.skewness": "2",
    "sibilants.wide_band.kurtosis": "2",
    "formants.num_voiced_frames": "2",
    "formants.whole_recording.num_voiced_frames": "2",
    "raw_h1_h2_db": "2",
    "spectral_tilt": "2",
    "jitter_local_percent": "3",
    "shimmer_local_percent": "3",
    "harmonicity.mean_hnr_db": "3",
    "intensity.mean_db": "3",
    "voice_quality.cpps_db": "2",
    "voice_quality.alpha_ratio_db": "2",
    "voice_quality.hammarberg_index_db": "2",
    "voice_quality.spectral_slope_db_per_oct": "2",
    "audio_info.effective_bandwidth_hz": "2",
    "audio_info.estimated_snr_db": "2",
    "audio_info.noise_floor_dbfs": "2",
    "audio_info.spl_stability_db": "2",
    # Exact paths: leaf names such as "scale" are too generic to version on their own.
    **{
        f"resonance_scale.{field}": "3"
        for field in (
            "scale",
            "interval_low",
            "interval_high",
            "voiced_s",
            "fit_rms_db",
            "template_variety",
        )
    },
    **_formant_methods(search=False),
}

_CEILING_SEARCH_METHOD_VERSIONS = _formant_methods(search=True)

# The provenance block makes every configuration-dependent method explicit.
CONDITIONAL_METHOD_FIELDS: tuple[str, ...] = tuple(_CEILING_SEARCH_METHOD_VERSIONS)

# How the person's edited words are timed (models/edited_transcript.py): unchanged words keep
# Whisper's timing and changed runs share the replaced span by character count. Forced
# alignment will be method 2. A report analyzed with edited words records it in its
# provenance under "transcript_edit", and the edited transcript in its consumed_by.
TRANSCRIPT_EDIT_METHOD_VERSION: str = "1"

# Transcript-first passage alignment and stress-specific formant medians.
READING_VOWELS_METHOD_VERSION = "2"

# How each phone-level alignment backend places dictionary phones, by ``AlignmentBackendName``;
# an alignment records its backend's entry in ``AlignmentResult.metadata["method_version"]``.
# ctc_wav2vec2: CTC Viterbi over CMUdict phones, wildcard for words outside the dictionary,
# frame times from the encoder geometry (engine/ctc_alignment.py). 2: a take over 30 s is read
# in overlapping model calls of at most 30 s, joined into one emission matrix that one trellis
# aligns with the whole transcript, so its phones move; a take of 30 s or less gets the numbers
# of version 1.
ALIGNMENT_METHOD_VERSIONS: dict[str, str] = {
    "ctc_wav2vec2": "2",
}

# How each transcription backend makes recording-relative words, by
# ``TranscriptResult.backend_name``; a transcript records its backend's entry as its
# ``method_version``. faster-whisper and mlx: the library's word timestamps, with hallucinated
# segments and non-words dropped (engine/transcript_cleanup.py). whisper.cpp, the browser
# candidate that no build enables until it is qualified: token timestamps split into words
# at word boundaries (web/app/inference/transcription-contract.ts reads its entry from the
# generated catalog).
TRANSCRIPTION_METHOD_VERSIONS: dict[str, str] = {
    "faster-whisper": "1",
    "mlx": "1",
    "whisper.cpp": "1",
}


def analysis_method_versions(*, ceiling_search: bool, per_vowel_only: bool) -> dict[str, str]:
    """Return the method versions an analysis under these settings stamps on its result.

    The settings alone decide the map (ADR 0013): *ceiling_search* is true when the
    corridor ceiling search is on and no fixed ceiling is set, and *per_vowel_only* when
    the formant mode is per-vowel, so the flat F1-F3 aliases hold the per-vowel
    aggregate and carry its version. Which branch one recording takes inside the search
    is a diagnostic on its formant result.
    """
    method_versions = dict(ANALYSIS_METHOD_VERSIONS)
    if ceiling_search:
        method_versions.update(_CEILING_SEARCH_METHOD_VERSIONS)
    if per_vowel_only:
        method_versions.update(
            {
                f"formants.f{i}_median": method_versions[
                    f"formants.per_vowel.aggregate.f{i}_median"
                ]
                for i in (1, 2, 3)
            }
        )
    return method_versions


def method_version(value: str | dict[str, str] | None, field: str) -> str:
    """Resolve a measurement's version; pre-versioning results use method 1."""
    if isinstance(value, dict):
        return value.get(field, value.get(field.rsplit(".", 1)[-1], "1"))
    return value or "1"
