"""Measurement definitions, independent of the serialized storage schema."""

ANALYSIS_METHOD_VERSIONS: dict[str, str] = {
    "center_of_gravity_hz": "3",
    "spread_hz": "3",
    "skewness": "3",
    "kurtosis": "3",

    "corrected_h1_h2_db": "2",
    "h1_a3_db": "2",
    "residual_h1_db": "2",

    "formants.per_vowel.aggregate.f1_median": "3",
    "formants.per_vowel.aggregate.f2_median": "3",
    "formants.per_vowel.aggregate.f3_median": "3",
    "formants.per_vowel.evidence.segment_count": "3",
    "formants.per_vowel.evidence.vowel_class_count": "3",
    "formants.per_vowel.evidence.mean_stability": "3",
}


def method_version(value: str | dict[str, str] | None, field: str) -> str:
    """Resolve a measurement's version; pre-versioning results use method 1."""
    if isinstance(value, dict):
        return value.get(field, value.get(field.rsplit(".", 1)[-1], "1"))
    return value or "1"


def method_mismatches(a: str | dict[str, str] | None, b: str | dict[str, str] | None) -> list[str]:
    """List changed measurement keys (or * for a global string change)."""
    keys = set(a if isinstance(a, dict) else ()) | set(b if isinstance(b, dict) else ())
    keys.add("*")
    return sorted(key for key in keys if method_version(a, key) != method_version(b, key))
