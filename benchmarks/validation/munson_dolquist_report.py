"""Offline Munson-Dolquist report for one ``munson-dolquist`` benchmark run.

Four tables, none of which feeds a metric, tolerance or baseline:

- comparator: our readings against the authors' Praat-based workbook values on the
  same files (a cross-lab comparator, not a reference);
- perturbation: within-pair ratios where one speaker's sentence appears in two
  resynthesis conditions, against the nominal 10% change;
- /s/ band: spectral moments on the frames our 16 kHz detector accepts, measured
  again on the 44.1 kHz source with several frequency windows;
- listener association: Spearman correlation between our readings and each listener
  group's answer shares, with a 95% interval from resampling speakers.
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path

import numpy as np
import parselmouth

from benchmarks.download import materialize_manifest
from benchmarks.manifest_munson_dolquist import build_manifest
from benchmarks.validation import munson_dolquist as md
from benchmarks.validation.munson_dolquist_markdown import render_markdown
from benchmarks.validation.munson_dolquist_sibilant_band import sibilant_band_moments
from vocal_analyzer.benchmark_reader.metric_lookup import numeric_metric

COMPARATOR_PAIRS: tuple[tuple[str | None, str, str], ...] = (
    ("pitch.median", "f0_hz", "Hz"),
    ("pitch.mean", "f0_hz", "Hz"),
    ("formants.vtl_cm", "avtl_cm", "cm"),
    ("voice_quality.raw_h1_h2_db", "h1_h2_db", "dB"),
    ("voice_quality.corrected_h1_h2_db", "h1_h2_db", "dB"),
    ("sibilants.center_of_gravity_hz", "s_m1_hz", "Hz"),
    ("sibilants.spread_hz", "s_m2_hz", "Hz"),
    (None, "vot_ms", "ms"),
    (None, "rate_syll_per_s", "syllables/s"),
    (None, "vsd_hz", "Hz"),
)
PERTURBATION_METRICS: tuple[str, ...] = (
    "pitch.median",
    "formants.formant_dispersion_hz",
    "formants.f1_median",
    "formants.f2_median",
    "formants.f3_median",
    "formants.vtl_cm",
)
# (numerator condition, denominator condition, the one factor they differ in). Every
# contrast differs in F0 alone or in the formants alone; f0_formants_raised over
# formants_lowered would differ in both and is left out.
CONTRASTS: tuple[tuple[md.Condition, md.Condition, str, float], ...] = (
    ("f0_lowered", "original", "F0 lowered (A over X)", 0.90),
    ("f0_raised", "original", "F0 raised (Y over X)", 1.10),
    ("formants_lowered", "original", "formants lowered (Z over X)", 0.90),
    ("f0_raised", "f0_lowered", "F0 raised over lowered (Y over A)", 1.10 / 0.90),
    ("f0_formants_raised", "f0_raised", "formants raised, F0 raised in both (B over Y)", 1.10),
)
ASSOCIATION_PREDICTORS: tuple[tuple[str, str], ...] = (
    ("ours", "pitch.median"),
    ("ours", "formants.formant_dispersion_hz"),
    ("ours", "formants.vtl_cm"),
    ("workbook", "f0_hz"),
    ("workbook", "avtl_cm"),
)
BOOTSTRAP_ITERATIONS = 2000
BOOTSTRAP_SEED = 1371


def spread(values: Sequence[float]) -> dict[str, float | int | None]:
    """Count, median, quartiles and range of ``values``."""
    if not values:
        return {"n": 0, "median": None, "p25": None, "p75": None, "min": None, "max": None}
    array = np.asarray(values, dtype=float)
    p25, median, p75 = np.percentile(array, [25, 50, 75])
    return {
        "n": len(values),
        "median": round(float(median), 4),
        "p25": round(float(p25), 4),
        "p75": round(float(p75), 4),
        "min": round(float(array.min()), 4),
        "max": round(float(array.max()), 4),
    }


def _ranks(values: np.ndarray) -> np.ndarray:
    _, inverse, counts = np.unique(values, return_inverse=True, return_counts=True)
    ends = np.cumsum(counts)
    return ((ends - counts + 1 + ends) / 2.0)[inverse]


def spearman(x: Sequence[float] | np.ndarray, y: Sequence[float] | np.ndarray) -> float | None:
    """Spearman rank correlation with tied values given their mean rank."""
    if len(x) < 3:
        return None
    rx, ry = _ranks(np.asarray(x, dtype=float)), _ranks(np.asarray(y, dtype=float))
    if rx.std() == 0 or ry.std() == 0:
        return None
    return float(np.corrcoef(rx, ry)[0, 1])


def speaker_bootstrap_interval(
    x: Sequence[float],
    y: Sequence[float],
    speakers: Sequence[str],
    *,
    iterations: int = BOOTSTRAP_ITERATIONS,
) -> tuple[float, float] | None:
    """95% percentile interval of Spearman's rho, resampling whole speakers."""
    by_speaker: dict[str, list[int]] = defaultdict(list)
    for index, speaker in enumerate(speakers):
        by_speaker[speaker].append(index)
    groups = list(by_speaker.values())
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    xs, ys = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    values: list[float] = []
    for _ in range(iterations):
        picked = rng.integers(0, len(groups), size=len(groups))
        indices = [i for g in picked for i in groups[g]]
        rho = spearman(xs[indices], ys[indices])
        if rho is not None:
            values.append(rho)
    if not values:
        return None
    low, high = np.percentile(values, [2.5, 97.5])
    return round(float(low), 3), round(float(high), 3)


def _rows_by_stem(
    results: Sequence[Mapping[str, object]], stimuli: Sequence[md.Stimulus]
) -> dict[str, Mapping[str, object]]:
    by_entry = {entry.entry_id: entry.source_name for entry in build_manifest(stimuli).entries}
    rows: dict[str, Mapping[str, object]] = {}
    for row in results:
        source = by_entry.get(str(row.get("entry_id")))
        result = row.get("result")
        if source is not None and isinstance(result, Mapping):
            rows[source.removesuffix(".wav")] = result
    return rows


def comparator_table(
    stimuli: Sequence[md.Stimulus], rows: Mapping[str, Mapping[str, object]]
) -> list[dict[str, object]]:
    """Ours minus workbook, per metric pair, over rated rows where both exist."""
    table: list[dict[str, object]] = []
    for metric, column, unit in COMPARATOR_PAIRS:
        ours: list[float] = []
        theirs: list[float] = []
        workbook: list[float] = []
        speakers: set[str] = set()
        for stimulus in stimuli:
            reference = (stimulus.acoustics or {}).get(column)
            if reference is None:
                continue
            workbook.append(reference)
            value = _metric(rows, stimulus.stem, metric) if metric is not None else None
            if value is not None:
                ours.append(value)
                theirs.append(reference)
                speakers.add(stimulus.speaker)
        table.append(
            {
                "metric": metric,
                "workbook": column,
                "unit": unit,
                "workbook_available": spread(workbook),
                "ours_paired": spread(ours),
                "workbook_paired": spread(theirs),
                "speakers_paired": len(speakers),
                "difference": spread([a - b for a, b in zip(ours, theirs, strict=True)]),
                "ratio": spread(
                    [a / b for a, b in zip(ours, theirs, strict=True) if b != 0 and unit != "dB"]
                ),
                "spearman": _rounded(spearman(ours, theirs)),
            }
        )
    return table


def perturbation_table(
    stimuli: Sequence[md.Stimulus], rows: Mapping[str, Mapping[str, object]]
) -> list[dict[str, object]]:
    """Ratios between two conditions of one speaker's sentence, per metric."""
    by_pair: dict[tuple[str, str], dict[str, md.Stimulus]] = defaultdict(dict)
    for stimulus in stimuli:
        by_pair[(stimulus.speaker, stimulus.sentence)][stimulus.condition] = stimulus
    table: list[dict[str, object]] = []
    for numerator, denominator, label, nominal_ratio in CONTRASTS:
        pairs = [
            (conditions[numerator], conditions[denominator])
            for conditions in by_pair.values()
            if numerator in conditions and denominator in conditions
        ]
        metrics: dict[str, object] = {}
        for metric in PERTURBATION_METRICS:
            metrics[metric] = spread(
                _ratios(
                    [
                        (_metric(rows, top.stem, metric), _metric(rows, bottom.stem, metric))
                        for top, bottom in pairs
                    ]
                )
            )
        for column in ("f0_hz", "avtl_cm"):
            metrics[f"workbook.{column}"] = spread(
                _ratios(
                    [
                        ((top.acoustics or {}).get(column), (bottom.acoustics or {}).get(column))
                        for top, bottom in pairs
                    ]
                )
            )
        table.append(
            {
                "contrast": f"{numerator}/{denominator}",
                "change": label,
                "nominal_ratio": round(nominal_ratio, 4),
                "pairs": len(pairs),
                "speakers": len({top.speaker for top, _ in pairs}),
                "ratios": metrics,
            }
        )
    return table


def _metric(rows: Mapping[str, Mapping[str, object]], stem: str, metric: str) -> float | None:
    row = rows.get(stem)
    return numeric_metric(row, metric) if row is not None else None


def _ratios(pairs: Sequence[tuple[float | None, float | None]]) -> list[float]:
    return [top / bottom for top, bottom in pairs if top is not None and bottom]


def _band_difference(
    rows: Sequence[Mapping[str, object]], upper: str, lower: str
) -> dict[str, float | int | None]:
    return spread([_f(r[upper]) - _f(r[lower]) for r in rows if None not in (r[upper], r[lower])])


def sibilant_table(
    stimuli: Sequence[md.Stimulus], rows: Mapping[str, Mapping[str, object]]
) -> dict[str, object]:
    """Per-row band moments and their summary against the run and the workbook."""
    manifest = build_manifest(stimuli)
    entries = {entry.source_name: entry for entry in manifest.entries}
    raw_paths = materialize_manifest(manifest)
    per_row: dict[str, dict[str, object]] = {}
    source_rates: dict[float, int] = defaultdict(int)
    for stimulus in stimuli:
        sound = parselmouth.Sound(raw_paths[entries[stimulus.filename].entry_id])
        source_rates[float(sound.sampling_frequency)] += 1
        moments = sibilant_band_moments(sound)
        if moments is not None:
            moments["run_cog_hz"] = _metric(rows, stimulus.stem, "sibilants.center_of_gravity_hz")
            moments["workbook_m1_hz"] = (stimulus.acoustics or {}).get("s_m1_hz")
            moments["workbook_m2_hz"] = (stimulus.acoustics or {}).get("s_m2_hz")
            per_row[stimulus.stem] = moments
    measured = list(per_row.values())
    band_keys = (
        f"{measure}_{band}_hz"
        for band in ("16k", "wide", "full", "native")
        for measure in ("cog", "spread")
    )
    m1_values = [
        s.acoustics["s_m1_hz"]
        for s in stimuli
        if s.acoustics and s.acoustics.get("s_m1_hz") is not None
    ]
    return {
        "rows_with_segments": len(per_row),
        "rows_matching_run_cog": sum(r["cog_16k_hz"] == r["run_cog_hz"] for r in per_row.values()),
        "speakers_with_segments": len({s.speaker for s in stimuli if s.stem in per_row}),
        "source_rates_hz": dict(sorted(source_rates.items())),
        **{key: spread([_f(r[key]) for r in measured if r[key] is not None]) for key in band_keys},
        **{
            f"{band}_minus_16k_{measure}_hz": _band_difference(
                measured, f"{measure}_{band}_hz", f"{measure}_16k_hz"
            )
            for band in ("wide", "full", "native")
            for measure in ("cog", "spread")
        },
        "workbook_m1_hz": spread([float(v) for v in m1_values if v is not None]),
        "workbook_m1_above_8k": sum(1 for v in m1_values if v is not None and v > 8000.0),
        **{
            f"{band}_minus_workbook_{moment}_hz": _band_difference(
                measured, f"{measure}_{band}_hz", f"workbook_{moment}_hz"
            )
            for band in ("16k", "wide", "full", "native")
            for moment, measure in (("m1", "cog"), ("m2", "spread"))
        },
        "per_row": per_row,
    }


def association_table(
    stimuli: Sequence[md.Stimulus],
    rows: Mapping[str, Mapping[str, object]],
    *,
    bootstrap_iterations: int = BOOTSTRAP_ITERATIONS,
) -> list[dict[str, object]]:
    """Spearman rho of each reading against each listener group's answer shares."""
    table: list[dict[str, object]] = []
    for source, predictor in ASSOCIATION_PREDICTORS:
        for group in md.LISTENER_GROUPS:
            for answer in md.GENDER_ANSWERS.values():
                xs: list[float] = []
                ys: list[float] = []
                speakers: list[str] = []
                for stimulus in stimuli:
                    if stimulus.listener_shares is None:
                        continue
                    value = (
                        _metric(rows, stimulus.stem, predictor)
                        if source == "ours"
                        else (stimulus.acoustics or {}).get(predictor)
                    )
                    if value is None:
                        continue
                    xs.append(value)
                    ys.append(stimulus.listener_shares[group][answer])
                    speakers.append(stimulus.speaker)
                interval = speaker_bootstrap_interval(
                    xs, ys, speakers, iterations=bootstrap_iterations
                )
                table.append(
                    {
                        "predictor": f"{source}.{predictor}",
                        "group": group,
                        "answer": answer,
                        "n": len(xs),
                        "speakers": len(set(speakers)),
                        "spearman": _rounded(spearman(xs, ys)),
                        "ci95": list(interval) if interval else None,
                    }
                )
    return table


def _f(value: object) -> float:
    assert isinstance(value, (int, float))
    return float(value)


def _rounded(value: float | None) -> float | None:
    return None if value is None else round(value, 3)


def build_report(
    results: Sequence[Mapping[str, object]],
    stimuli: Sequence[md.Stimulus],
    *,
    include_sibilant_band: bool = True,
) -> dict[str, object]:
    rows = _rows_by_stem(results, stimuli)
    rated = [s for s in stimuli if s.rated]
    conditions: dict[str, int] = defaultdict(int)
    for stimulus in stimuli:
        conditions[stimulus.condition] += 1
    return {
        "source": md.ATTRIBUTION,
        "rows": {
            "stimuli": len(stimuli),
            "rated": len(rated),
            "analysed": sum(1 for s in stimuli if s.stem in rows),
            "speakers": len({s.speaker for s in stimuli}),
            "rated_speakers": len({s.speaker for s in rated}),
            "by_condition": dict(sorted(conditions.items())),
        },
        "comparator": comparator_table(rated, rows),
        "perturbation": perturbation_table(stimuli, rows),
        "sibilant_band": sibilant_table(stimuli, rows) if include_sibilant_band else None,
        "listener_association": association_table(rated, rows),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--json", type=Path)
    parser.add_argument("--markdown", type=Path)
    parser.add_argument("--skip-sibilant-band", action="store_true")
    args = parser.parse_args()
    metadata = json.loads((args.run_dir / "metadata.json").read_text())
    if metadata["suite"] != "munson-dolquist":
        parser.error("expected a munson-dolquist benchmark run")
    results = json.loads((args.run_dir / "results.json").read_text())
    report = build_report(
        results, md.load_stimuli(), include_sibilant_band=not args.skip_sibilant_band
    )
    json_path = args.json or args.run_dir / "munson-dolquist-report.json"
    markdown_path = args.markdown or args.run_dir / "munson-dolquist-report.md"
    json_path.write_text(json.dumps(report, indent=2) + "\n")
    markdown_path.write_text(render_markdown(report))
    print(markdown_path)


if __name__ == "__main__":
    main()
