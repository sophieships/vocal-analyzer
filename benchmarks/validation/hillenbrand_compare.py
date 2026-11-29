"""Compare two Hillenbrand runs token by token against the corpus steady-state labels.

Each run is the ``tokens.csv`` that ``make bench-hillenbrand`` writes. The CSV carries the saved
F1-F4 medians but not the labels, so the labels come from ``vowdata.dat`` in the cached archive.
"""

from __future__ import annotations

import csv
import zipfile
from collections.abc import Mapping
from pathlib import Path

from benchmarks.validation.hillenbrand import Readings, corpus_archive, parse_acoustics
from benchmarks.validation_report import error_statistics
from vocal_analyzer.benchmark_reader.tolerances import METRIC_TOLERANCES

FORMANTS = ("f1", "f2", "f3", "f4")
TOLERANCES = tuple(METRIC_TOLERANCES[f"formants.{name}_median"] for name in FORMANTS)


def read_tokens(path: Path) -> dict[str, dict[str, object]]:
    """Read one run's ``tokens.csv``: group, saved F1-F4 (None when empty), broad-pole flag."""
    with path.open(newline="", encoding="utf-8") as handle:
        return {
            row["token"]: {
                "group": row["group"],
                "estimate_hz": tuple(
                    float(row[f"{name}_hz"]) if row[f"{name}_hz"] else None for name in FORMANTS
                ),
                "broad_pole_candidate": row["broad_pole_candidate"] == "True",
            }
            for row in csv.DictReader(handle)
        }


def steady_state_labels() -> dict[str, Readings]:
    """The human-edited steady-state F1-F4 per token from the digest-pinned archive."""
    with zipfile.ZipFile(corpus_archive()) as archive:
        table = parse_acoustics(archive.read("vowdata.dat").decode("ascii"))
    return {token: row.steady_hz for token, row in table.items()}


def _formant_comparison(
    tokens: list[str],
    index: int,
    candidate: Mapping[str, Mapping[str, object]],
    baseline: Mapping[str, Mapping[str, object]],
    labels: Mapping[str, Readings],
    margin_hz: float,
) -> dict[str, object]:
    tolerance = TOLERANCES[index]
    labeled = [token for token in tokens if labels[token][index] is not None]

    def errors(run: Mapping[str, Mapping[str, object]]) -> dict[str, float]:
        return {
            token: run[token]["estimate_hz"][index] - labels[token][index]  # type: ignore[index]
            for token in labeled
            if run[token]["estimate_hz"][index] is not None  # type: ignore[index]
        }

    def run_summary(run_errors: dict[str, float]) -> dict[str, object]:
        within = sum(
            abs(error) <= tolerance.allowed_delta(labels[token][index])  # type: ignore[arg-type]
            for token, error in run_errors.items()
        )
        return {
            "compared": len(run_errors),
            "missing": len(labeled) - len(run_errors),
            "mae_hz": error_statistics(list(run_errors.values()))["mae"] if run_errors else None,
            "within_tolerance": within / len(run_errors) if run_errors else None,
        }

    new, old = errors(candidate), errors(baseline)
    both = new.keys() & old.keys()
    return {
        "labeled": len(labeled),
        "candidate": run_summary(new),
        "baseline": run_summary(old),
        "matched": len(both),
        "matched_mae_hz": {
            name: error_statistics([run[t] for t in both])["mae"] if both else None
            for name, run in (("baseline", old), ("candidate", new))
        },
        "better": sum(abs(new[t]) < abs(old[t]) - margin_hz for t in both),
        "worse": sum(abs(new[t]) > abs(old[t]) + margin_hz for t in both),
        "lost": len(old.keys() - new.keys()),
        "gained": len(new.keys() - old.keys()),
    }


def compare_runs(
    candidate: Mapping[str, Mapping[str, object]],
    baseline: Mapping[str, Mapping[str, object]],
    labels: Mapping[str, Readings],
    *,
    margin_hz: float,
) -> dict[str, object]:
    """Per formant: each run's MAE and tolerance rate, and tokens better or worse by > margin.

    A token is better when its candidate absolute error is more than ``margin_hz`` below the
    baseline's, worse when more than ``margin_hz`` above. ``lost`` and ``gained`` count labeled
    tokens whose estimate went missing or appeared. The #1357 broad-pole candidates are the
    baseline run's flagged tokens, so both runs are scored on the same tokens.
    """
    if candidate.keys() != baseline.keys():
        raise ValueError("The two runs do not cover the same tokens")
    all_tokens = sorted(baseline)
    cohorts = {
        "all": all_tokens,
        "children": [t for t in all_tokens if baseline[t]["group"] == "children"],
        "broad_pole_candidates": [t for t in all_tokens if baseline[t]["broad_pole_candidate"]],
    }
    return {
        "margin_hz": margin_hz,
        "cohorts": {
            cohort: {
                "tokens": len(tokens),
                **{
                    name: _formant_comparison(tokens, i, candidate, baseline, labels, margin_hz)
                    for i, name in enumerate(FORMANTS)
                },
            }
            for cohort, tokens in cohorts.items()
        },
    }


def compare_run_dirs(candidate: Path, baseline: Path, *, margin_hz: float) -> dict[str, object]:
    return compare_runs(
        read_tokens(candidate / "tokens.csv"),
        read_tokens(baseline / "tokens.csv"),
        steady_state_labels(),
        margin_hz=margin_hz,
    )
