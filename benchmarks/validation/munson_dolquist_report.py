"""Offline Munson-Dolquist report for one ``munson-dolquist`` benchmark run.

Four tables, none of which feeds a metric, tolerance or baseline:

- comparator: our readings against the authors' Praat-based workbook values on the
  same files (a cross-lab comparator, not a reference);
- perturbation: within-pair ratios where one speaker's sentence appears in two
  resynthesis conditions, against the nominal 10% change;
- /s/ band: spectral moments on the frames our 16 kHz detector accepts, computed
  again at 1 kHz to the Nyquist frequency of the 44.1 kHz source;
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

from benchmarks.download import materialize_entry
from benchmarks.manifest_munson_dolquist import build_manifest
from benchmarks.metric_lookup import numeric_metric
from benchmarks.validation import munson_dolquist as md
from benchmarks.validation.munson_dolquist_sibilant_band import sibilant_band_moments

COMPARATOR_PAIRS: tuple[tuple[str, str], ...] = (
    ("pitch.median", "f0_hz"),
    ("pitch.mean", "f0_hz"),
    ("formants.vtl_cm", "avtl_cm"),
    ("voice_quality.raw_h1_h2_db", "h1_h2_db"),
    ("voice_quality.corrected_h1_h2_db", "h1_h2_db"),
    ("sibilants.center_of_gravity_hz", "s_m1_hz"),
    ("sibilants.spread_hz", "s_m2_hz"),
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
CONTRASTS: tuple[tuple[md.Condition, md.Condition, str], ...] = (
    ("f0_lowered", "original", "F0 lowered 10% (A over X)"),
    ("formants_lowered", "original", "formants lowered 10% (Z over X)"),
    ("f0_raised", "f0_lowered", "F0 raised 10% over lowered 10% (Y over A)"),
    ("f0_formants_raised", "f0_raised", "formants raised 10%, F0 raised in both (B over Y)"),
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
    for metric, column in COMPARATOR_PAIRS:
        ours: list[float] = []
        theirs: list[float] = []
        for stimulus in stimuli:
            row = rows.get(stimulus.stem)
            value = numeric_metric(row, metric) if row is not None else None
            reference = (stimulus.acoustics or {}).get(column)
            if value is not None and reference is not None:
                ours.append(value)
                theirs.append(reference)
        table.append(
            {
                "metric": metric,
                "workbook": column,
                "difference": spread([a - b for a, b in zip(ours, theirs, strict=True)]),
                "ratio": spread([a / b for a, b in zip(ours, theirs, strict=True) if b != 0]),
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
    for numerator, denominator, label in CONTRASTS:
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


def sibilant_table(
    stimuli: Sequence[md.Stimulus], rows: Mapping[str, Mapping[str, object]]
) -> dict[str, object]:
    """Per-row band moments and their summary against the run and the workbook."""
    manifest = build_manifest(stimuli)
    entries = {entry.source_name: entry for entry in manifest.entries}
    per_row: dict[str, dict[str, object]] = {}
    for stimulus in stimuli:
        raw = materialize_entry(manifest, entries[stimulus.filename])
        moments = sibilant_band_moments(parselmouth.Sound(str(raw)))
        if moments is not None:
            moments["run_cog_hz"] = _metric(rows, stimulus.stem, "sibilants.center_of_gravity_hz")
            moments["workbook_m1_hz"] = (stimulus.acoustics or {}).get("s_m1_hz")
            per_row[stimulus.stem] = moments
    full = [r for r in per_row.values() if r["cog_full_hz"] is not None]
    with_m1 = [r for r in full if r["workbook_m1_hz"] is not None]
    m1_values = [
        s.acoustics["s_m1_hz"]
        for s in stimuli
        if s.acoustics and s.acoustics.get("s_m1_hz") is not None
    ]
    return {
        "rows_with_segments": len(per_row),
        "rows_matching_run_cog": sum(r["cog_16k_hz"] == r["run_cog_hz"] for r in per_row.values()),
        "full_minus_16k_cog_hz": spread([_f(r["cog_full_hz"]) - _f(r["cog_16k_hz"]) for r in full]),
        "full_minus_16k_spread_hz": spread(
            [_f(r["spread_full_hz"]) - _f(r["spread_16k_hz"]) for r in full]
        ),
        "cog_16k_hz": spread([_f(r["cog_16k_hz"]) for r in full]),
        "cog_wide_hz": spread([_f(r["cog_wide_hz"]) for r in full]),
        "cog_full_hz": spread([_f(r["cog_full_hz"]) for r in full]),
        "workbook_m1_hz": spread([float(v) for v in m1_values if v is not None]),
        "workbook_m1_above_8k": sum(1 for v in m1_values if v is not None and v > 8000.0),
        "16k_minus_workbook_m1_hz": spread(
            [_f(r["cog_16k_hz"]) - _f(r["workbook_m1_hz"]) for r in with_m1]
        ),
        "wide_minus_workbook_m1_hz": spread(
            [_f(r["cog_wide_hz"]) - _f(r["workbook_m1_hz"]) for r in with_m1]
        ),
        "full_minus_workbook_m1_hz": spread(
            [_f(r["cog_full_hz"]) - _f(r["workbook_m1_hz"]) for r in with_m1]
        ),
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
            "by_condition": dict(sorted(conditions.items())),
        },
        "comparator": comparator_table(rated, rows),
        "perturbation": perturbation_table(stimuli, rows),
        "sibilant_band": sibilant_table(stimuli, rows) if include_sibilant_band else None,
        "listener_association": association_table(rated, rows),
    }


def render_markdown(report: Mapping[str, object]) -> str:
    """Render the report's summary tables as Markdown."""
    rows = report["rows"]
    assert isinstance(rows, Mapping)
    lines = [
        "# Munson-Dolquist 2025 report",
        "",
        f"{rows['analysed']} of {rows['stimuli']} stimuli analyzed, {rows['rated']} rated, "
        f"{rows['speakers']} speakers. Conditions: "
        + ", ".join(f"{k} {v}" for k, v in dict(rows["by_condition"]).items())
        + ".",
        "",
        "## Comparator (ours minus workbook, rated rows)",
        "",
        "| Ours | Workbook | n | median diff | IQR | median ratio | Spearman |",
        "| --- | --- | ---: | ---: | --- | ---: | ---: |",
    ]
    for item in _items(report["comparator"]):
        diff, ratio = _mapping(item["difference"]), _mapping(item["ratio"])
        lines.append(
            f"| `{item['metric']}` | `{item['workbook']}` | {diff['n']} | {diff['median']} | "
            f"{diff['p25']} to {diff['p75']} | {ratio['median']} | {item['spearman']} |"
        )
    lines += [
        "",
        "## Perturbation (ratio of paired conditions, median [IQR])",
        "",
        "| Contrast | pairs | speakers | "
        + " | ".join(
            f"`{m}`" for m in (*PERTURBATION_METRICS, "workbook.f0_hz", "workbook.avtl_cm")
        )
        + " |",
        "| --- | ---: | ---: | "
        + " | ".join("---" for _ in range(len(PERTURBATION_METRICS) + 2))
        + " |",
    ]
    for item in _items(report["perturbation"]):
        ratios = _mapping(item["ratios"])
        cells = []
        for value in ratios.values():
            stats = _mapping(value)
            cells.append(f"{stats['median']} [{stats['p25']}, {stats['p75']}] n={stats['n']}")
        lines.append(
            f"| {item['change']} | {item['pairs']} | {item['speakers']} | "
            + " | ".join(cells)
            + " |"
        )
    band = report.get("sibilant_band")
    if isinstance(band, Mapping):
        lines += ["", "## /s/ band", ""]
        for key, value in band.items():
            if key != "per_row":
                lines.append(f"- `{key}`: {json.dumps(value)}")
    lines += [
        "",
        "## Listener association (Spearman rho, 95% speaker-bootstrap interval)",
        "",
        "| Predictor | Group | Answer | n | rho | 95% CI |",
        "| --- | --- | --- | ---: | ---: | --- |",
    ]
    for item in _items(report["listener_association"]):
        lines.append(
            f"| `{item['predictor']}` | {item['group']} | {item['answer']} | {item['n']} | "
            f"{item['spearman']} | {item['ci95']} |"
        )
    return "\n".join(lines) + "\n"


def _items(value: object) -> list[Mapping[str, object]]:
    assert isinstance(value, list)
    return [item for item in value if isinstance(item, Mapping)]


def _mapping(value: object) -> Mapping[str, object]:
    assert isinstance(value, Mapping)
    return value


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--json", type=Path)
    parser.add_argument("--markdown", type=Path)
    parser.add_argument("--skip-sibilant-band", action="store_true")
    args = parser.parse_args()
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
