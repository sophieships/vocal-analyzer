"""Measurement definitions, independent of the serialized storage schema."""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from vocal_analyzer.engine.formant_analysis import PreparedFormantAnalysis
    from vocal_analyzer.models.results import FormantResult

ANALYSIS_METHOD_VERSIONS: dict[str, str] = {
    "center_of_gravity_hz": "4",
    "spread_hz": "4",
    "skewness": "4",
    "kurtosis": "4",
    # Exact paths, so the leaf keys above do not apply to the wide-band moments (#1467).
    "sibilants.wide_band.center_of_gravity_hz": "1",
    "sibilants.wide_band.spread_hz": "1",
    "sibilants.wide_band.skewness": "1",
    "sibilants.wide_band.kurtosis": "1",

    "corrected_h1_h2_db": "2",
    "h1_a3_db": "2",

    # Exact paths: leaf names such as "scale" are too generic to version on their own (#1477).
    **{
        f"resonance_scale.{field}": "2"
        for field in (
            "scale", "interval_low", "interval_high", "voiced_s", "fit_rms_db",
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

_REDUCED_ORDER_METHOD_VERSIONS: dict[str, str] = {
    **{f"formants.f{i}_median": "5" for i in (1, 2, 3)},
    **{f"formants.whole_recording.f{i}_median": "5" for i in (1, 2, 3)},
    **{
        f"{prefix}.{field}": version
        for prefix in ("formants", "formants.whole_recording")
        for field, version in (
            ("f4_median", "2"),
            ("formant_ceiling_hz", "2"),
            ("formant_dispersion_hz", "3"),
            ("vtl_cm", "3"),
        )
    },
    "formants.per_vowel.formant_ceiling_hz": "2",
    **{f"formants.per_vowel.aggregate.f{i}_median": "6" for i in (1, 2, 3)},
    **{
        f"formants.per_vowel.evidence.{field}": "4"
        for field in ("segment_count", "vowel_class_count", "mean_stability")
    },
    **{
        f"formants.per_vowel.vowel_segments.{field}": "2"
        for field in (
            "start_time", "end_time", "duration", "f1", "f2", "f3",
            "stability_score", "vowel_class",
        )
    },
    **{
        f"formants.per_vowel.vowel_summaries.{field}": "2"
        for field in (
            "vowel_class", "count", "f1_median", "f2_median", "f3_median", "f1_std", "f2_std",
        )
    },
    "corrected_h1_h2_db": "3",
    "h1_a3_db": "3",
    "f0_tilt_coherence.score": "2",
    "f0_tilt_coherence.classification": "2",
}

# An adopted same-ceiling F4 refit (#1351) replaces the saved F4, so F4 and the
# measurements computed from it change; F1-F3 and everything built only on them do not.
_F4_REFIT_METHOD_VERSIONS: dict[str, str] = {
    f"{prefix}.{field}": version
    for prefix in ("formants", "formants.whole_recording")
    for field, version in (
        ("f4_median", "3"),
        ("formant_dispersion_hz", "4"),
        ("vtl_cm", "4"),
    )
}

# The provenance block makes every configuration-dependent method explicit.
CONDITIONAL_METHOD_FIELDS: tuple[str, ...] = tuple(
    dict.fromkeys([*_REDUCED_ORDER_METHOD_VERSIONS, *_F4_REFIT_METHOD_VERSIONS])
)

# How the person's edited words are timed (models/edited_transcript.py): unchanged words keep
# Whisper's timing and changed runs share the replaced span by character count. Forced
# alignment (#1236) will be method 2. A report analyzed with edited words records it in its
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
# candidate that no build enables until #1255 admits it: token timestamps split into words
# at word boundaries (web/app/inference/transcription-contract.ts reads its entry from the
# generated catalog).
TRANSCRIPTION_METHOD_VERSIONS: dict[str, str] = {
    "faster-whisper": "1",
    "mlx": "1",
    "whisper.cpp": "1",
}


def analysis_method_versions(
    *,
    ceiling_search_ran: bool,
    reduced_order_search_ran: bool,
    f4_refit_adopted: bool,
    per_vowel_only: bool,
) -> dict[str, str]:
    """Return the method versions an analysis stamps on its result.

    The surplus-pole retry (#878) changes the method only when the extra
    model order is evaluated, even if the original order wins. Flat F1-F3
    aliases distinguish whole-recording medians (5) from per-vowel-only
    aggregates (6) under this expanded search. The F4 refit (#1351) changes
    the method only when its F4 is adopted.
    """
    method_versions = dict(ANALYSIS_METHOD_VERSIONS)
    if ceiling_search_ran:
        method_versions.update({
            "formants.formant_dispersion_hz": "2",
            "formants.vtl_cm": "2",
            **{f"formants.f{i}_median": "3" for i in (1, 2, 3)},
        })
    if reduced_order_search_ran:
        method_versions.update(_REDUCED_ORDER_METHOD_VERSIONS)
    if per_vowel_only:
        version = "6" if reduced_order_search_ran else "4"
        method_versions.update({f"formants.f{i}_median": version for i in (1, 2, 3)})
    if f4_refit_adopted:
        method_versions.update(_F4_REFIT_METHOD_VERSIONS)
    return method_versions



def formant_path_method_versions(
    analysis: "PreparedFormantAnalysis | None",
    formants: "FormantResult",
    *,
    optimize_ceiling: bool,
) -> dict[str, str]:
    """Return the method versions for the formant path an analysis executed.

    Below the formant sample-rate floor there is no formant analysis, so the
    ceiling-search stamp follows *optimize_ceiling*. The F4 refit's values reach
    only the whole-recording block, so a result without one carries no refit
    stamps.
    """
    return analysis_method_versions(
        ceiling_search_ran=(
            analysis.ceiling_search_ran if analysis is not None else optimize_ceiling
        ),
        reduced_order_search_ran=analysis is not None and analysis.reduced_order_search_ran,
        f4_refit_adopted=(
            formants.whole_recording is not None
            and analysis is not None
            and analysis.f4_refit_adopted
        ),
        per_vowel_only=formants.whole_recording is None and formants.per_vowel is not None,
    )


def method_version(value: str | dict[str, str] | None, field: str) -> str:
    """Resolve a measurement's version; pre-versioning results use method 1."""
    if isinstance(value, dict):
        return value.get(field, value.get(field.rsplit(".", 1)[-1], "1"))
    return value or "1"
