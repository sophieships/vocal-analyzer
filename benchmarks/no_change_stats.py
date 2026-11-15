"""Measurement-error statistics for groups of recordings of a voice that did not change.

A group holds recordings that should measure the same (one actor repeating one sentence,
or one speaker reading several sentences). The pooled within-group variance is the
one-way ANOVA mean square within; its square root is the standard error of measurement
(SEM), and the minimal detectable change at 95 % is ``1.96 * sqrt(2) * SEM`` (#1376).
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import combinations, pairwise
from statistics import fmean, stdev
from typing import Any

import numpy as np

from benchmarks.repeatability import _stats

MDC95_FACTOR = 1.96 * math.sqrt(2.0)


@dataclass(frozen=True)
class GroupValues:
    """One group's values for one metric, in member order; None is a missing value."""

    group_id: str
    speaker_id: str
    values: tuple[float | None, ...]


def sum_of_squares(values: Sequence[float]) -> tuple[float, int]:
    """Return the squared deviations from the mean and the degrees of freedom."""
    if len(values) < 2:
        return 0.0, 0
    mean = fmean(values)
    return sum((value - mean) ** 2 for value in values), len(values) - 1


def pooled_within_variance(groups: Sequence[Sequence[float]]) -> float | None:
    """Mean square within over groups with two or more values; None without any."""
    pairs = [sum_of_squares(values) for values in groups]
    df = sum(d for _, d in pairs)
    return sum(ss for ss, _ in pairs) / df if df else None


def mdc95(sem: float) -> float:
    """Minimal detectable change at 95 % confidence for one SEM."""
    return MDC95_FACTOR * sem


def speaker_bootstrap_sem(
    by_speaker: Mapping[str, Sequence[Sequence[float]]], *, seed: int, resamples: int
) -> tuple[float, float] | None:
    """95 % percentile interval of the SEM, resampling speakers with replacement."""
    pairs = [[sum_of_squares(values) for values in groups] for groups in by_speaker.values()]
    ss = np.array([sum(s for s, _ in rows) for rows in pairs])
    df = np.array([sum(d for _, d in rows) for rows in pairs])
    if len(ss) < 2:
        return None
    draws = np.random.default_rng(seed).integers(0, len(ss), size=(resamples, len(ss)))
    sem = np.sqrt(ss[draws].sum(axis=1) / df[draws].sum(axis=1))
    low, high = np.percentile(sem, [2.5, 97.5])
    return float(low), float(high)


def metric_statistics(
    groups: Sequence[GroupValues], *, ordered: bool, seed: int = 0, resamples: int = 2000
) -> dict[str, Any]:
    """Return the no-change statistics for one metric in one stratum.

    Missing values are dropped and counted. A group left with fewer than two values
    contributes nothing. ``ordered`` reports the mean signed difference between
    consecutive members (the second take minus the first).
    """
    dropped = sum(value is None for group in groups for value in group.values)
    used = [
        (group, [v for v in group.values if v is not None])
        for group in groups
        if sum(v is not None for v in group.values) >= 2
    ]
    by_speaker: dict[str, list[list[float]]] = {}
    for group, values in used:
        by_speaker.setdefault(group.speaker_id, []).append(values)
    msw = pooled_within_variance([values for _, values in used])
    sem = math.sqrt(msw) if msw is not None else None
    abs_diffs = [abs(b - a) for _, values in used for a, b in combinations(values, 2)]
    signed = [b - a for _, values in used for a, b in pairwise(values)]
    speaker_means = [fmean([v for values in rows for v in values]) for rows in by_speaker.values()]
    between_sd = stdev(speaker_means) if len(speaker_means) >= 2 else None
    interval = speaker_bootstrap_sem(by_speaker, seed=seed, resamples=resamples)
    return {
        "groups": len(used),
        "speakers": len(by_speaker),
        "recordings": sum(len(values) for _, values in used),
        "dropped_missing": dropped,
        "msw": msw,
        "sem": sem,
        "mdc95": mdc95(sem) if sem is not None else None,
        "sem_ci95": list(interval) if interval else None,
        "mdc95_ci95": [mdc95(bound) for bound in interval] if interval else None,
        "abs_difference": _stats(abs_diffs),
        "mean_signed_difference": fmean(signed) if ordered and signed else None,
        "between_speaker_sd": between_sd,
        "between_speaker_sd_over_sem": between_sd / sem if between_sd is not None and sem else None,
    }
