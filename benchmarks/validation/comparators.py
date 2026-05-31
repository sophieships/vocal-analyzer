"""Independent or offline comparators for gold-standard validation lanes.

Comparator helpers return a ``ComparatorResult`` without making heavyweight
tools part of the default runtime. Some wrappers call optional third-party
extractors, while the voice-quality path reads a documented offline-export CSV
fixture. Gold-standard rows can record the comparator result alongside our own
measurements and let ``compare_to_baseline`` emit ``comparator_delta`` findings
when the two diverge.
"""

from __future__ import annotations

import csv
import logging
from collections.abc import Mapping
from math import isfinite
from pathlib import Path
from typing import Final, Literal, TypedDict

logger = logging.getLogger(__name__)

ComparatorName = Literal["pyin", "voice_quality_offline"]
DEFAULT_VOICE_QUALITY_REFERENCE_CSV: Final[Path] = (
    Path(__file__).with_name("frozen_voice_quality_offline_fixture_v1.csv")
)
OPENSMILE_VOICE_QUALITY_REFERENCE_CSV: Final[Path] = (
    Path(__file__).with_name("frozen_voice_quality_offline_fixture_v2_opensmile.csv")
)
DEFAULT_VOICE_QUALITY_REFERENCE_CSVS: Final[tuple[Path, ...]] = (
    OPENSMILE_VOICE_QUALITY_REFERENCE_CSV,
    DEFAULT_VOICE_QUALITY_REFERENCE_CSV,
)


class OkResult(TypedDict):
    """Successful external extractor reading for a single audio file."""

    comparator: ComparatorName
    status: Literal["ok"]
    reason: None
    values: dict[str, float]


class SkippedResult(TypedDict):
    """External extractor did not run because an optional prerequisite is absent."""

    comparator: ComparatorName
    status: Literal["skipped"]
    reason: str
    values: dict[str, float]


class ErrorResult(TypedDict):
    """External extractor ran but could not produce usable values."""

    comparator: ComparatorName
    status: Literal["error"]
    reason: str
    values: dict[str, float]


ComparatorResult = OkResult | SkippedResult | ErrorResult


def _skipped(comparator: ComparatorName, reason: str) -> ComparatorResult:
    return {"comparator": comparator, "status": "skipped", "reason": reason, "values": {}}


def _error(comparator: ComparatorName, reason: str) -> ComparatorResult:
    return {"comparator": comparator, "status": "error", "reason": reason, "values": {}}


def _ok(comparator: ComparatorName, values: dict[str, float]) -> ComparatorResult:
    return {"comparator": comparator, "status": "ok", "reason": None, "values": values}


def _load_error_types() -> tuple[type[BaseException], ...]:
    """Return the concrete exception types ``librosa.load`` can raise."""
    errors: tuple[type[BaseException], ...] = (
        FileNotFoundError,
        IsADirectoryError,
        ValueError,
    )
    try:
        import soundfile
    except ImportError:
        return errors
    libsnd_error = getattr(soundfile, "LibsndfileError", None)
    if isinstance(libsnd_error, type) and issubclass(libsnd_error, BaseException):
        errors = (*errors, libsnd_error)
    return errors


def _pyin_error_types() -> tuple[type[BaseException], ...]:
    """Return the concrete exception types ``librosa.pyin`` can raise."""
    errors: tuple[type[BaseException], ...] = (ValueError,)
    try:
        from librosa.util.exceptions import ParameterError
    except ImportError:
        return errors
    errors = (*errors, ParameterError)
    return errors


def pyin_pitch(audio_path: Path) -> ComparatorResult:
    """Return pYIN pitch summary values or a structured skip result."""
    try:
        import librosa
        import numpy as np
    except ImportError:
        return _skipped("pyin", "dep_missing")

    if not audio_path.exists():
        return _error("pyin", f"audio_missing: {audio_path}")

    load_errors = _load_error_types()
    try:
        samples, sample_rate = librosa.load(str(audio_path), sr=None, mono=True)
    except load_errors as exc:
        logger.exception("librosa.load failed for %s", audio_path)
        return _error("pyin", f"load_failed: {type(exc).__name__}: {exc}")

    if samples.size == 0:
        return _error("pyin", "empty_audio")

    pyin_errors = _pyin_error_types()
    try:
        f0, _voiced_flag, _voiced_prob = librosa.pyin(
            samples,
            sr=sample_rate,
            fmin=float(librosa.note_to_hz("C2")),
            fmax=float(librosa.note_to_hz("C7")),
        )
    except pyin_errors as exc:
        logger.exception("librosa.pyin failed for %s", audio_path)
        return _error("pyin", f"pyin_failed: {type(exc).__name__}: {exc}")

    voiced_values = f0[np.isfinite(f0)]
    if voiced_values.size == 0:
        return _ok("pyin", {"median_hz": float("nan"), "percentage_voiced": 0.0})

    median = float(np.median(voiced_values))
    percentage_voiced = float(voiced_values.size) / float(f0.size)
    if not isfinite(median):
        return _error("pyin", "non_finite_median")
    return _ok(
        "pyin",
        {"median_hz": median, "percentage_voiced": percentage_voiced},
    )


def voice_quality_offline_reference(
    entry_id: str,
    reference_csv: Path | None = None,
) -> ComparatorResult:
    """Load frozen/offline voice-quality fixture metrics for one benchmark row.

    The default path layers the real openSMILE jitter/shimmer export over the
    older analyzer-captured continuity fixture. First CSV wins per metric, so
    CPPS remains on the v1 fixture while jitter/shimmer come from openSMILE.
    """
    csv_paths = (
        (reference_csv,)
        if reference_csv is not None
        else DEFAULT_VOICE_QUALITY_REFERENCE_CSVS
    )
    if reference_csv is not None and not reference_csv.exists():
        return _skipped("voice_quality_offline", "reference_file_missing")

    values: dict[str, float] = {}
    errors: list[str] = []
    saw_reference_file = False
    try:
        for csv_path in csv_paths:
            if not csv_path.exists():
                continue
            saw_reference_file = True
            with csv_path.open(newline="", encoding="utf-8") as handle:
                reader = csv.DictReader(handle)
                required_columns = {"entry_id", "comparator", "metric_path", "value"}
                if reader.fieldnames is None or not required_columns <= set(reader.fieldnames):
                    missing = sorted(required_columns - set(reader.fieldnames or ()))
                    return _error(
                        "voice_quality_offline",
                        f"missing_columns: {','.join(missing)}",
                    )
                for row in reader:
                    if _csv_cell(row, "entry_id") != entry_id:
                        continue
                    comparator_name = _csv_cell(row, "comparator")
                    if comparator_name != "voice_quality_offline":
                        errors.append(
                            f"unsupported_comparator: {comparator_name or '<blank>'}",
                        )
                        continue
                    metric_path = _csv_cell(row, "metric_path")
                    if not metric_path:
                        errors.append("missing_metric_path")
                        continue
                    if metric_path in values:
                        continue
                    raw_value = _csv_cell(row, "value")
                    if not raw_value:
                        errors.append(f"missing_value: {metric_path}")
                        continue
                    try:
                        value = float(raw_value)
                    except (TypeError, ValueError):
                        errors.append(f"non_numeric_value: {metric_path}")
                        continue
                    if not isfinite(value):
                        errors.append(f"non_finite_value: {metric_path}")
                        continue
                    values[metric_path] = value
    except (OSError, csv.Error, UnicodeDecodeError) as exc:
        logger.exception("Failed to read voice-quality reference CSV %s", csv_paths)
        return _error("voice_quality_offline", f"read_failed: {type(exc).__name__}: {exc}")

    if not saw_reference_file:
        return _skipped("voice_quality_offline", "reference_file_missing")
    if errors:
        return _error("voice_quality_offline", "; ".join(errors))
    if not values:
        return _error("voice_quality_offline", f"entry_missing: {entry_id}")
    return _ok("voice_quality_offline", values)


def _csv_cell(row: Mapping[str, str | None], column: str) -> str:
    return (row.get(column) or "").strip()
