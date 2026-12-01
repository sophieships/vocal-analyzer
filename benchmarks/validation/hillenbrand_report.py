"""Run the research-local Hillenbrand suite and write descriptive results."""

from __future__ import annotations

import argparse
import csv
import logging
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median

from benchmarks.validation.hillenbrand import VOWELS, corpus_archive, iter_tokens
from benchmarks.validation.hillenbrand_analysis import (
    TOLERANCES,
    Comparison,
    TokenResult,
    score_token,
)
from benchmarks.validation_report import error_statistics
from vocal_analyzer.benchmark_reader.paths import ARTIFACTS_DIR

GROUPS = ("men", "women", "children")


def _percent(count: int, total: int) -> str:
    return f"{100 * count / total:.1f}%" if total else "-"


def _metric(rows: list[Comparison], index: int) -> str:
    pairs = [(row.reference_hz[index], row.estimate_hz[index]) for row in rows]
    with_reference = [(ref, obs) for ref, obs in pairs if ref is not None]
    valid = [(ref, obs) for ref, obs in with_reference if obs is not None]
    errors = [obs - ref for ref, obs in valid]
    within = sum(abs(obs - ref) <= TOLERANCES[index].allowed_delta(ref) for ref, obs in valid)
    error_stats = "- / - / -"
    if errors:
        stats = error_statistics(errors)
        error_stats = f"{stats['bias']:+.1f} / {stats['mae']:.1f} / {stats['rmse']:.1f}"
    reference_missing = _percent(len(pairs) - len(with_reference), len(pairs))
    estimate_missing = _percent(len(with_reference) - len(valid), len(with_reference))
    return " / ".join(
        (error_stats, reference_missing, estimate_missing, _percent(within, len(valid)))
    )


def _error_tables(results: list[TokenResult]) -> list[str]:
    strata = defaultdict(list, {("Overall", "All tokens"): results})
    for row in results:
        strata["Cohort", row.group].append(row)
        strata["Vowel", row.vowel].append(row)
        strata["F0 bin", row.f0_bin].append(row)
        strata["Cohort and F0", f"{row.group}, {row.f0_bin}"].append(row)
    f0_bins = ("<180 Hz", "180-<220 Hz", "220-260 Hz", ">260 Hz", "missing")
    labels = [("Overall", "All tokens"), *(("Cohort", group) for group in GROUPS)]
    labels += [("Vowel", vowel) for vowel in VOWELS] + [("F0 bin", f0) for f0 in f0_bins]
    labels += [("Cohort and F0", f"{group}, {f0}") for group in GROUPS for f0 in f0_bins]
    lines = ["## Formant error by cohort, vowel and reference F0 bin", ""]
    header = """### {path}

| Split | Stratum | Tokens | F1 | F2 | F3 | F4 |
| --- | --- | ---: | --- | --- | --- | --- |"""
    for path in results[0].comparisons:
        lines.extend(header.format(path=path.capitalize()).splitlines())
        for dimension, label in labels:
            if not (cohort := strata.get((dimension, label))):
                continue
            comparisons = [row.comparisons[path] for row in cohort]
            count = len(comparisons[0].reference_hz)
            cells = [_metric(comparisons, i) for i in range(count)] + ["-"] * (4 - count)
            lines.append(f"| {dimension} | {label} | {len(cohort)} | " + " | ".join(cells) + " |")
        lines.append("")
    return lines


def _f4_flags(row: TokenResult) -> tuple[bool, bool, bool, bool, bool]:
    expected, saved = row.comparisons["saved"].reference_hz, row.comparisons["saved"].estimate_hz
    f4, f3 = saved[3], saved[2]
    b4 = row.f4_bandwidth_hz
    broad = b4 is not None and b4 > 600
    close = f4 is not None and f3 is not None and f4 - f3 <= 400
    tolerance = TOLERANCES[3].allowed_delta(expected[3]) if expected[3] is not None else None
    low = tolerance is not None and f4 is not None and expected[3] - f4 > tolerance
    f5_matches = (
        tolerance is not None
        and row.f5_hz is not None
        and abs(row.f5_hz - expected[3]) <= tolerance
    )
    f3_matches = (
        expected[2] is not None
        and f3 is not None
        and abs(f3 - expected[2]) <= TOLERANCES[2].allowed_delta(expected[2])
    )
    candidate = low and f5_matches and f3_matches and b4 is not None and b4 >= 900
    return broad, close, low, f5_matches, candidate


def _paired_ceiling_table(cohorts: dict[str, list[TokenResult]]) -> list[str]:
    lines = [
        "## F4 ceiling comparison on common tokens",
        "",
        "| Cohort | F4 labels | Matched tokens | Saved MAE (Hz) | Heuristic MAE (Hz) |"
        " Saved missing (%) | Heuristic missing (%) |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for group, rows in cohorts.items():
        saved_errors, heuristic_errors = [], []
        labels = saved_missing = heuristic_missing = 0
        for row in rows:
            saved_comparison = row.comparisons["saved"]
            reference, saved = saved_comparison.reference_hz[3], saved_comparison.estimate_hz[3]
            heuristic = row.comparisons["saved, heuristic ceiling"].estimate_hz[3]
            if reference is None:
                continue
            labels += 1
            saved_missing += saved is None
            heuristic_missing += heuristic is None
            if saved is not None and heuristic is not None:
                saved_errors.append(abs(saved - reference))
                heuristic_errors.append(abs(heuristic - reference))
        saved_mae = f"{mean(saved_errors):.1f}" if saved_errors else "-"
        heuristic_mae = f"{mean(heuristic_errors):.1f}" if heuristic_errors else "-"
        lines.append(
            f"| {group} | {labels} | {len(saved_errors)} | {saved_mae} | {heuristic_mae} |"
            f" {_percent(saved_missing, labels)} | {_percent(heuristic_missing, labels)} |"
        )
    return lines


def _f4_and_ceiling_tables(results: list[TokenResult]) -> list[str]:
    cohorts = {"all": results, **{g: [row for row in results if row.group == g] for g in GROUPS}}
    cohorts = {group: rows for group, rows in cohorts.items() if rows}
    lines = [
        "## Saved F4 and broad-pole diagnostic",
        "",
        "| Cohort | Tokens | F4 labels | Compared | Median signed error (Hz) |"
        " Median abs. error (Hz) | B4 >600 Hz | F4-F3 <=400 Hz | F4 low | F5 matches |"
        " Median candidates | Window evaluable | Window matches | Candidates with window match |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"
        " ---: | ---: | ---: | ---: |",
    ]
    for group, rows in cohorts.items():
        pairs = [
            (c.reference_hz[3], c.estimate_hz[3]) for c in (r.comparisons["saved"] for r in rows)
        ]
        errors = [obs - ref for ref, obs in pairs if ref is not None and obs is not None]
        flags = [_f4_flags(row) for row in rows]
        flag_counts = " | ".join(str(sum(values)) for values in zip(*flags, strict=True))
        evaluable = sum(row.broad_pole_in_window is not None for row in rows)
        matches = sum(row.broad_pole_in_window is True for row in rows)
        overlap = sum(
            flag[-1] and row.broad_pole_in_window is True
            for row, flag in zip(rows, flags, strict=True)
        )
        n = sum(ref is not None for ref, _ in pairs)
        signed, absolute = (
            (f"{median(errors):+.1f}", f"{median(map(abs, errors)):.1f}") if errors else ("-", "-")
        )
        lines.append(
            f"| {group} | {len(rows)} | {n} | {len(errors)} | {signed} | {absolute} |"
            f" {flag_counts} | {evaluable} | {matches} | {overlap} |"
        )
    lines += [
        "",
        *_paired_ceiling_table(cohorts),
        "",
        "## Selected ceilings",
        "",
        "| Ceiling (Hz) | Men | Women | Children |",
        "| ---: | ---: | ---: | ---: |",
    ]
    counts = Counter((row.ceiling_hz, row.group) for row in results)
    for ceiling in sorted({row.ceiling_hz for row in results if row.ceiling_hz is not None}):
        lines.append(
            f"| {ceiling:.0f} | " + " | ".join(str(counts[ceiling, g]) for g in GROUPS) + " |"
        )
    lines.append("| Missing | " + " | ".join(str(counts[None, g]) for g in GROUPS) + " |")
    return lines


def render_report(results: list[TokenResult]) -> str:
    duration = sum(row.duration_s for row in results)
    used = sum(row.ceiling_search_ran for row in results)
    reduced = sum(row.reduced_order_search_ran for row in results)
    refit = sum(row.f4_refit_adopted for row in results)
    judge_gap = mean(row.judge_difference_ms for row in results)
    outside = sum(row.judge_marks_outside_nucleus for row in results)
    introduction = f"""# Hillenbrand 1995 natural-speech formant benchmark

Each table uses one full corpus run from `make bench-hillenbrand`.

The suite measured {len(results):,} /hVd/ tokens ({duration:.2f} s). The ceiling search selected
a ceiling for {used:,} tokens, tried reduced order on {reduced:,} tokens and took F4 from a
four-formant refit on {refit:,} tokens.
[1995 vowel study](https://doi.org/10.1121/1.411872)

The saved and heuristic rows compare whole-recording medians with `vowdata.dat` steady-state
labels. The judge window uses aligned per-vowel F1-F3 and a diagnostic F4 median. The 20%,
50% and 80% rows compare point estimates from the selected Burg track with timed labels.
The judge window stays inside the vowel nucleus. Mean absolute judge difference: {judge_gap:.2f} ms.
Judge marks outside the nucleus: {outside}.

Each formant cell gives signed bias / MAE / RMSE (Hz), then reference missing / estimate
missing / within tolerance (%). Estimate missing uses labeled tokens as the denominator.
Error and tolerance rates use pairs with both measurements present. The descriptive limit is
the larger of 80/120/150 Hz or 3% for F1/F2/F3, and the larger of 180 Hz or 4% for F4.

For the broad-pole diagnostic, the median candidate screen uses whole-recording medians. The
judge-window check requires B4 of at least 900 Hz, low F4, F5 within the F4 tolerance and F3 within
its own tolerance at the same voiced time. A window is evaluable when it has both reference labels
and at least one voiced time with all four track values. The ceiling comparison computes MAE on
matched tokens and missing rates over all F4 labels. `tokens.csv` carries token diagnostics.
"""
    return "\n".join([introduction, *_error_tables(results), *_f4_and_ceiling_tables(results), ""])


def write_result(output: Path, results: list[TokenResult]) -> None:
    output.mkdir(parents=True, exist_ok=True)
    (output / "report.md").write_text(render_report(results), encoding="utf-8")
    with (output / "tokens.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        identifiers = "token group vowel f0_bin ceiling_hz heuristic_ceiling_hz"
        search_flags = "ceiling_search_ran reduced_order_search_ran f4_refit_adopted"
        f4_flags = (
            "b4_gt_600_hz f4_f3_gap_le_400_hz f4_low f5_matches broad_pole_candidate"
            " broad_pole_in_judge_window"
        )
        measurements = [*(f"f{i}_hz" for i in range(1, 6)), "b4_hz", "saved_f4_error_hz"]
        writer.writerow(
            [*identifiers.split(), *search_flags.split(), *measurements, *f4_flags.split()]
        )
        for row in results:
            saved = row.comparisons["saved"]
            ref, obs = saved.reference_hz[3], saved.estimate_hz[3]
            f4_error = round(obs - ref, 1) if ref is not None and obs is not None else None
            writer.writerow(
                (
                    row.token_id,
                    row.group,
                    row.vowel,
                    row.f0_bin,
                    row.ceiling_hz,
                    row.heuristic_ceiling_hz,
                    row.ceiling_search_ran,
                    row.reduced_order_search_ran,
                    row.f4_refit_adopted,
                    *saved.estimate_hz,
                    row.f5_hz,
                    row.f4_bandwidth_hz,
                    f4_error,
                    *_f4_flags(row),
                    row.broad_pole_in_window,
                )
            )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ARTIFACTS_DIR / "hillenbrand")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING)
    logging.getLogger("benchmarks.transfer").setLevel(logging.INFO)
    results = [score_token(token) for token in iter_tokens(corpus_archive())]
    write_result(args.output, results)
    print(f"Wrote {len(results):,} token results and aggregate tables to {args.output}")


if __name__ == "__main__":
    main()
