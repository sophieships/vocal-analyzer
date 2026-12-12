"""Measurement definitions, independent of the serialized storage schema."""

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
    "f0_tilt_coherence.score": "4",
    "f0_tilt_coherence.classification": "4",
    "center_of_gravity_hz": "4",
    "spread_hz": "4",
    "skewness": "4",
    "kurtosis": "4",
    # Exact paths, so the leaf keys above do not apply to the wide-band moments.
    "sibilants.wide_band.center_of_gravity_hz": "1",
    "sibilants.wide_band.spread_hz": "1",
    "sibilants.wide_band.skewness": "1",
    "sibilants.wide_band.kurtosis": "1",
    "corrected_h1_h2_db": "2",
    "h1_a3_db": "2",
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
    "formants.per_vowel.aggregate.f1_median": "4",
    "formants.per_vowel.aggregate.f2_median": "4",
    "formants.per_vowel.aggregate.f3_median": "4",
    "formants.per_vowel.evidence.segment_count": "3",
    "formants.per_vowel.evidence.vowel_class_count": "3",
    "formants.per_vowel.evidence.mean_stability": "3",
}

# Every measurement read from the fit the corridor ceiling search selects, including its
# surplus-pole retry and its four-formant F4 refit, under the setting
# that runs the search (ADR 0013). Each number is one no build wrote for that field before;
# F4, dispersion and VTL were 3, 4 and 4 before the refit existed.
_CEILING_SEARCH_METHOD_VERSIONS: dict[str, str] = {
    **{
        f"{prefix}.{field}": version
        for prefix in ("formants", "formants.whole_recording")
        for field, version in (
            ("f1_median", "7"),
            ("f2_median", "7"),
            ("f3_median", "7"),
            ("f4_median", "4"),
            ("formant_ceiling_hz", "3"),
            ("formant_dispersion_hz", "5"),
            ("vtl_cm", "5"),
        )
    },
    "formants.per_vowel.formant_ceiling_hz": "3",
    **{f"formants.per_vowel.aggregate.f{i}_median": "8" for i in (1, 2, 3)},
    **{
        f"formants.per_vowel.evidence.{field}": "5"
        for field in ("segment_count", "vowel_class_count", "mean_stability")
    },
    **{
        f"formants.per_vowel.vowel_segments.{field}": "3"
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
        f"formants.per_vowel.vowel_summaries.{field}": "3"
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
    "corrected_h1_h2_db": "4",
    "h1_a3_db": "4",
    "f0_tilt_coherence.score": "5",
    "f0_tilt_coherence.classification": "5",
}

# The provenance block makes every configuration-dependent method explicit.
CONDITIONAL_METHOD_FIELDS: tuple[str, ...] = tuple(_CEILING_SEARCH_METHOD_VERSIONS)

# How the person's edited words are timed (models/edited_transcript.py): unchanged words keep
# Whisper's timing and changed runs share the replaced span by character count. Forced
# alignment will be method 2. A report analyzed with edited words records it in its
# provenance under "transcript_edit", and the edited transcript in its consumed_by.
TRANSCRIPT_EDIT_METHOD_VERSION: str = "1"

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
