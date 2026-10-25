"""Measurement definitions, independent of the serialized storage schema."""

ANALYSIS_METHOD_VERSIONS: dict[str, str] = {
    "center_of_gravity_hz": "4",
    "spread_hz": "4",
    "skewness": "4",
    "kurtosis": "4",

    "corrected_h1_h2_db": "2",
    "h1_a3_db": "2",
    "residual_h1_db": "2",

    "formants.per_vowel.aggregate.f1_median": "4",
    "formants.per_vowel.aggregate.f2_median": "4",
    "formants.per_vowel.aggregate.f3_median": "4",
    "formants.per_vowel.evidence.segment_count": "3",
    "formants.per_vowel.evidence.vowel_class_count": "3",
    "formants.per_vowel.evidence.mean_stability": "3",
}

# Fields the analyzer stamps above method 1 only for some recordings (a searched
# formant ceiling, or per-vowel-only formants); elsewhere they are absent and read
# as "1". The provenance block writes them explicitly.
CONDITIONAL_METHOD_FIELDS: tuple[str, ...] = (
    "formants.formant_dispersion_hz",
    "formants.vtl_cm",
    "formants.f1_median",
    "formants.f2_median",
    "formants.f3_median",
)



def analysis_method_versions(*, ceiling_search_ran: bool, per_vowel_only: bool) -> dict[str, str]:
    """Return the method versions an analysis stamps on its result.

    The ceiling search's plausibility floor and identity cost (#484) change
    formants measured at a searched ceiling only; a fixed max_formant or the
    pitch heuristic keeps method 1. Formant medians taken from per-vowel
    segments alone, with no whole-recording track, are method 4.
    """
    method_versions = dict(ANALYSIS_METHOD_VERSIONS)
    if ceiling_search_ran:
        method_versions.update({
            "formants.formant_dispersion_hz": "2",
            "formants.vtl_cm": "2",
            **{f"formants.f{i}_median": "3" for i in (1, 2, 3)},
        })
    if per_vowel_only:
        method_versions.update({f"formants.f{i}_median": "4" for i in (1, 2, 3)})
    return method_versions

def method_version(value: str | dict[str, str] | None, field: str) -> str:
    """Resolve a measurement's version; pre-versioning results use method 1."""
    if isinstance(value, dict):
        return value.get(field, value.get(field.rsplit(".", 1)[-1], "1"))
    return value or "1"
