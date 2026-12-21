"""The session-listing headline scalars the jobs index caches on each row."""

from __future__ import annotations

from typing import Any, Final

from vocal_analyzer.models.results import VALID_CONFIDENCE_LEVELS
from vocal_analyzer.models.session import CAPTURE_FIELDS, SESSION_HEADLINE_KEYS

# Denormalized session-listing headline scalars, cached on each row so the web
# session list can skip reading + json-parsing result.json per session.
# SESSION_HEADLINE_KEYS (models.session) names the metrics in a listing
# item's "headlines" dict; duration_seconds rides along as a fourth cached scalar but is a top-level
# listing field, not a headline. The metric keys and the columns line up
# positionally. Values are floats end-to-end (MetricDisplay.value is
# float | None), so the REAL columns round-trip them unchanged and the cached
# fast path agrees with the blob fallback (rows written before the columns
# existed).
_HEADLINE_METRIC_KEYS: Final = (*SESSION_HEADLINE_KEYS, "duration_seconds")
HEADLINE_COLUMNS: Final = (
    "headline_f0",
    "headline_formant_dispersion",
    "headline_pitch_expressiveness",
    "headline_resonance_scale",
    "duration_seconds",
)


def extract_headline_values(result: dict[str, Any] | None) -> tuple[float | None, ...]:
    """Pluck the denormalized headline scalars from a result blob, in column order.

    Returns all-``None`` when the result is absent or carries no metrics list;
    otherwise ``None`` in each position whose metric (or value) is missing. The
    same extraction feeds the write-time columns and the blob fallback, so the
    listing is identical whichever path serves it.
    """
    raw_metrics = (result or {}).get("metrics")
    metrics = raw_metrics if isinstance(raw_metrics, list) else []
    by_key = {m.get("key"): m for m in metrics if isinstance(m, dict)}
    analysis = (result or {}).get("analysis")
    raw_rs = analysis.get("resonance_scale") if isinstance(analysis, dict) else None
    fallback_rs = (
        float(raw_rs["scale"])
        if isinstance(raw_rs, dict) and isinstance(raw_rs.get("scale"), (int, float))
        else None
    )
    values: list[float | None] = []
    for key in _HEADLINE_METRIC_KEYS:
        entry = by_key.get(key)
        value = entry.get("value") if isinstance(entry, dict) else None
        if value is None and key == "resonance_scale":
            value = fallback_rs
        values.append(value)
    return tuple(values)


def capture_summary(result: dict[str, Any] | None) -> dict[str, Any]:
    """Recording conditions and saved measurement details for Progress."""
    analysis = (result or {}).get("analysis")
    if not isinstance(analysis, dict):
        return {}
    audio = analysis.get("audio_info")
    scale = analysis.get("resonance_scale")
    summary: dict[str, Any] = {}
    if isinstance(audio, dict) and "sample_rate" in audio:
        summary["audio_info"] = {key: audio[key] for key in CAPTURE_FIELDS if key in audio}
    if isinstance(scale, dict) and "voiced_s" in scale:
        summary["resonance_scale_voiced_s"] = scale["voiced_s"]
    evidence = analysis.get("metric_evidence")
    pitch = evidence.get("pitch") if isinstance(evidence, dict) else None
    if isinstance(pitch, dict) and pitch.get("confidence") in VALID_CONFIDENCE_LEVELS:
        summary["pitch_confidence"] = pitch["confidence"]
    for block, field, name in (
        ("pitch", "iqr_hz", "pitch_iqr_hz"),
        ("sibilants", "center_of_gravity_hz", "sibilant_cog_hz"),
        ("sibilants", "total_duration_s", "sibilant_duration_s"),
    ):
        source = analysis.get(block)
        if isinstance(source, dict) and type(source.get(field)) in (float, int):
            summary[name] = source[field]
    return summary
