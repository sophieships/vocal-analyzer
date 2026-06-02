"""Descriptive longitudinal PROM/acoustic trend helpers."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from math import isfinite, sqrt
from typing import Final

from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.prom.tvq_mtf import TVQMtfResponse

PROM_LONGITUDINAL_SCHEMA_VERSION: Final[str] = "prom-longitudinal-v1"
PROM_CORRELATION_BOUNDARY: Final[str] = (
    "descriptive_correlation_only_not_causal_or_diagnostic"
)
DEFAULT_PROM_PAIRING_WINDOW_DAYS: Final[int] = 30


@dataclass(frozen=True)
class AnalysisMetricPoint:
    """One saved analysis reduced to trendable metrics."""

    job_id: str
    created_at: str
    metrics: dict[str, float]

    def to_dict(self) -> dict[str, object]:
        return {
            "job_id": self.job_id,
            "created_at": self.created_at,
            "metrics": dict(self.metrics),
        }


@dataclass(frozen=True)
class PromCorrelation:
    """Pearson correlation between TVQ-MtF total and one acoustic metric."""

    metric: str
    n: int
    pearson_r: float | None
    boundary: str = PROM_CORRELATION_BOUNDARY

    def to_dict(self) -> dict[str, object]:
        return {
            "metric": self.metric,
            "n": self.n,
            "pearson_r": self.pearson_r,
            "boundary": self.boundary,
        }


def analysis_point_from_result(
    *,
    job_id: str,
    created_at: str,
    result: AnalysisResult,
) -> AnalysisMetricPoint:
    """Extract trendable acoustic/perceptual metrics from an analysis result."""
    metrics: dict[str, float] = {
        "pitch_median_hz": float(result.pitch.median),
        "pitch_mean_hz": float(result.pitch.mean),
        "pitch_range_hz": float(result.pitch.range),
        "hnr_db": float(result.harmonicity.mean_hnr_db),
    }
    whole = result.formants.whole_recording
    if whole is not None and whole.formant_dispersion_hz is not None:
        metrics["formant_dispersion_hz"] = float(whole.formant_dispersion_hz)
    if result.voice_quality is not None:
        if result.voice_quality.raw_h1_h2_db is not None:
            metrics["raw_h1_h2_db"] = float(result.voice_quality.raw_h1_h2_db)
        if result.voice_quality.cpps_db is not None:
            metrics["cpps_db"] = float(result.voice_quality.cpps_db)
    if result.voice_quality_perception is not None:
        metrics["pvqd_severity"] = float(result.voice_quality_perception.severity)
        metrics["pvqd_roughness"] = float(result.voice_quality_perception.roughness)
        metrics["pvqd_breathiness"] = float(
            result.voice_quality_perception.breathiness
        )
        metrics["pvqd_strain"] = float(result.voice_quality_perception.strain)
    return AnalysisMetricPoint(
        job_id=job_id,
        created_at=created_at,
        metrics={key: value for key, value in metrics.items() if isfinite(value)},
    )


def build_prom_trend_report(
    *,
    responses: list[TVQMtfResponse],
    analysis_points: list[AnalysisMetricPoint],
    max_pairing_days: int = DEFAULT_PROM_PAIRING_WINDOW_DAYS,
) -> dict[str, object]:
    """Pair PROM rows with saved analyses and report descriptive correlations."""
    if max_pairing_days < 0:
        raise ValueError("max_pairing_days must be non-negative")
    ordered_responses = sorted(responses, key=lambda row: _datetime_sort_key(row.created_at))
    ordered_analysis = sorted(
        analysis_points,
        key=lambda row: (_datetime_sort_key(row.created_at), row.job_id),
    )
    pairs = _pair_nearest_by_timestamp(
        ordered_responses,
        ordered_analysis,
        max_pairing_days=max_pairing_days,
    )
    metric_names = sorted({name for _, point in pairs for name in point.metrics})
    correlations = [
        _correlate_metric(metric_name, pairs)
        for metric_name in metric_names
    ]
    return {
        "schema_version": PROM_LONGITUDINAL_SCHEMA_VERSION,
        "boundary": PROM_CORRELATION_BOUNDARY,
        "response_count": len(ordered_responses),
        "analysis_count": len(ordered_analysis),
        "paired_count": len(pairs),
        "max_pairing_days": max_pairing_days,
        "pairing_policy": "nearest_unused_analysis_within_window_earlier_timestamp_wins_ties",
        "responses": [response.to_dict() for response in reversed(ordered_responses)],
        "analysis_points": [point.to_dict() for point in reversed(ordered_analysis)],
        "correlations": [correlation.to_dict() for correlation in correlations],
    }


def _pair_nearest_by_timestamp(
    responses: list[TVQMtfResponse],
    analysis_points: list[AnalysisMetricPoint],
    *,
    max_pairing_days: int,
) -> list[tuple[TVQMtfResponse, AnalysisMetricPoint]]:
    """Pair each PROM row with the nearest unused analysis timestamp.

    Ties are resolved by the pre-sorted analysis order: earlier timestamp, then
    job ID. Analyses outside ``max_pairing_days`` are left unpaired.
    """
    max_delta = timedelta(days=max_pairing_days)
    remaining = [
        (point, parsed)
        for point in analysis_points
        if (parsed := _parse_iso_datetime_or_none(point.created_at)) is not None
    ]
    pairs: list[tuple[TVQMtfResponse, AnalysisMetricPoint]] = []
    for response in responses:
        if not remaining:
            break
        response_time = _parse_iso_datetime_or_none(response.created_at)
        if response_time is None:
            continue
        best = min(
            remaining,
            key=lambda point: abs((point[1] - response_time).total_seconds()),
        )
        if abs(best[1] - response_time) > max_delta:
            continue
        remaining.remove(best)
        pairs.append((response, best[0]))
    pairs.sort(key=lambda pair: _datetime_sort_key(pair[0].created_at))
    return pairs


def _correlate_metric(
    metric_name: str,
    pairs: list[tuple[TVQMtfResponse, AnalysisMetricPoint]],
) -> PromCorrelation:
    xs: list[float] = []
    ys: list[float] = []
    for response, point in pairs:
        value = point.metrics.get(metric_name)
        if value is None or not isfinite(value):
            continue
        xs.append(float(response.score.total))
        ys.append(value)
    return PromCorrelation(
        metric=metric_name,
        n=len(xs),
        pearson_r=_pearson(xs, ys),
    )


def _pearson(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) != len(ys) or len(xs) < 2:
        return None
    mean_x = sum(xs) / len(xs)
    mean_y = sum(ys) / len(ys)
    centered_x = [value - mean_x for value in xs]
    centered_y = [value - mean_y for value in ys]
    denom_x = sum(value * value for value in centered_x)
    denom_y = sum(value * value for value in centered_y)
    if denom_x <= 0 or denom_y <= 0:
        return None
    numerator = sum(x * y for x, y in zip(centered_x, centered_y, strict=True))
    return round(numerator / sqrt(denom_x * denom_y), 6)


def parse_iso_datetime(value: str) -> datetime:
    """Parse persisted ISO timestamps for tests and future windowed pairing."""
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _parse_iso_datetime_or_none(value: str) -> datetime | None:
    try:
        return parse_iso_datetime(value)
    except ValueError:
        return None


def _datetime_sort_key(value: str) -> datetime:
    return _parse_iso_datetime_or_none(value) or datetime.max.replace(tzinfo=UTC)
