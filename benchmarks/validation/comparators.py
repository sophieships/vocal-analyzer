"""Independent external comparators for gold-standard validation lanes.

Each comparator wraps a third-party extractor and returns a ``ComparatorResult``.
Comparators are intentionally optional: the ``validation-comparators`` extra is
not installed in the default environment, so the skip path returns a structured
result rather than raising. Gold-standard rows can record the comparator result
alongside our own measurements and let ``compare_to_baseline`` emit
``comparator_delta`` findings when the two diverge.
"""

from __future__ import annotations

import logging
from math import isfinite
from pathlib import Path
from typing import Literal, TypedDict

logger = logging.getLogger(__name__)

ComparatorName = Literal["pyin"]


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
