"""Survey which Burg setting explains the positive F1 bias on klattwerk sketches.

Default ``analyze_file`` overestimates F1 by more than the 80 Hz bound on three
klattwerk sketches inside the anchor safe domain (165/1150/i, 165/1150/u and
220/1050/a; the ``_F1_BIAS`` xfails in ``tests/test_synthesis/test_round_trip.py``).
This survey renders those three tracts at their own F0 and across an F0 sweep,
runs the production preprocessing, pitch and corridor ceiling search, and then
re-runs the Burg analysis while varying one setting at a time from production:
the ceiling over the corridor grid, the number of formants, the window length
and the pre-emphasis frequency. Every measurement goes through the production
whole-recording median, and errors are measured minus the rendered target.

The parameter table names the setting whose variation brings F1-F3 inside the
round-trip bounds on the most biased renders. A second sweep re-renders every
survey sketch at source spectral tilts from 0 to 24 dB and measures each at the
production pre-emphasis and at the candidate values, because the klattwerk
sketches use an untilted source while real voices fall off with frequency.

``--pre-emphasis-trial HZ`` instead runs one registry benchmark leg with every
Burg analysis at that pre-emphasis frequency and writes its shift against the
leg's blessed baseline. The survey is evidence, not a gate, and it
changes no analyzer default.
"""

from __future__ import annotations

import argparse
import dataclasses
import statistics
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from benchmarks import f1_bias_trial
from benchmarks.f1_bias_measurements import (
    ANALYSIS_CONFIG,
    CEILING,
    PARAMETERS,
    SWEEP_VALUES,
    TILT_PRE_EMPHASIS_HZ,
    TILT_SWEEP_DB,
    Tract,
    survey_render,
    survey_renders,
    survey_tilt_render,
)
from benchmarks.reporting import (
    environment_metadata,
    git_metadata,
    now_utc,
    timestamp_slug,
    write_json,
)
from benchmarks.suites import corridor_choices
from vocal_analyzer.benchmark_reader.paths import ARTIFACTS_DIR

SURVEY_DIR = ARTIFACTS_DIR / "f1-bias-survey"


def _within(errors: Sequence[float | None], bounds: Sequence[float]) -> list[bool]:
    return [
        error is not None and abs(error) <= bound
        for error, bound in zip(errors, bounds, strict=True)
    ]


@dataclass(frozen=True)
class ParameterEffect:
    """What sweeping one setting did to F1 on one render.

    ``best_value`` is the swept value with the smallest |F1 error| among those
    that keep F2 and F3 inside their bounds, so a value that trades F1 for a
    lost F2 or F3 never counts. ``passes`` is True when F1 is inside its bound
    there too.
    """

    parameter: str
    production_value: float
    f1_error_min_hz: float
    f1_error_max_hz: float
    best_value: float | None
    best_f1_error_hz: float | None
    passes: bool


def parameter_effects(row: Mapping[str, Any]) -> list[ParameterEffect]:
    """Summarize each swept setting of one survey row."""
    bounds = row["bounds_hz"]
    effects = []
    for name in PARAMETERS:
        points = [point for point in row["sweeps"][name] if point["errors_hz"][0] is not None]
        f1_errors = [point["errors_hz"][0] for point in points]
        eligible = [point for point in points if all(_within(point["errors_hz"], bounds)[1:])]
        best = min(eligible, key=lambda point: abs(point["errors_hz"][0]), default=None)
        effects.append(
            ParameterEffect(
                parameter=name,
                production_value=row["production"][name],
                f1_error_min_hz=min(f1_errors),
                f1_error_max_hz=max(f1_errors),
                best_value=None if best is None else best["value"],
                best_f1_error_hz=None if best is None else best["errors_hz"][0],
                passes=best is not None and all(_within(best["errors_hz"], bounds)),
            )
        )
    return effects


def production_errors(row: Mapping[str, Any]) -> list[float | None]:
    """F1-F3 errors at the production settings, read from the ceiling sweep."""
    ceiling = row["production"][CEILING]
    point = next(point for point in row["sweeps"][CEILING] if point["value"] == ceiling)
    return list(point["errors_hz"])


def is_biased(row: Mapping[str, Any]) -> bool:
    """True for an in-domain render whose production F1 error exceeds its bound."""
    f1_error = production_errors(row)[0]
    return (
        row["inside_safe_domain"] and f1_error is not None and abs(f1_error) > row["bounds_hz"][0]
    )


@dataclass(frozen=True)
class ParameterSummary:
    """One setting's effect across the biased renders."""

    parameter: str
    biased_renders: int
    renders_fixed: int
    median_f1_reduction_hz: float | None
    values_fixing_all: tuple[float, ...]


def _values_fixing_all(biased: Sequence[Mapping[str, Any]], name: str) -> tuple[float, ...]:
    if not biased:
        return ()
    passing = [
        {
            point["value"]
            for point in row["sweeps"][name]
            if all(_within(point["errors_hz"], row["bounds_hz"]))
        }
        for row in biased
    ]
    return tuple(sorted(set.intersection(*passing)))


def summarize(rows: Sequence[Mapping[str, Any]]) -> list[ParameterSummary]:
    """Count, per setting, the biased renders that one swept value brings inside all bounds.

    The reduction is production |F1 error| minus |F1 error| at the best value,
    over the biased renders where a best value exists. ``values_fixing_all``
    lists the swept values that bring every biased render inside all bounds,
    the candidates for a single default.
    """
    biased = [row for row in rows if is_biased(row)]
    summaries = []
    for index, name in enumerate(PARAMETERS):
        fixed = 0
        reductions = []
        for row in biased:
            effect = parameter_effects(row)[index]
            fixed += effect.passes
            if effect.best_f1_error_hz is not None:
                reductions.append(abs(production_errors(row)[0]) - abs(effect.best_f1_error_hz))
        summaries.append(
            ParameterSummary(
                parameter=name,
                biased_renders=len(biased),
                renders_fixed=fixed,
                median_f1_reduction_hz=(
                    round(statistics.median(reductions), 2) if reductions else None
                ),
                values_fixing_all=_values_fixing_all(biased, name),
            )
        )
    return summaries


def explaining_parameter(summaries: Sequence[ParameterSummary]) -> str | None:
    """The setting that fixes the most biased renders, ties broken by median reduction."""
    candidates = [summary for summary in summaries if summary.renders_fixed > 0]
    if not candidates:
        return None
    return max(
        candidates,
        key=lambda summary: (summary.renders_fixed, summary.median_f1_reduction_hz or 0.0),
    ).parameter


@dataclass(frozen=True)
class TiltSummary:
    """One (source tilt, pre-emphasis) cell over the in-domain renders.

    ``passing`` counts renders with F1-F3 all inside their bounds, ``f1_over``
    renders whose measured F1 error exceeds its bound (a missing F1 fails
    ``passing`` without counting here), and ``f2_f3_lost`` renders whose
    F2 or F3 is missing or outside its bound.
    """

    tilt_db: float
    pre_emphasis_hz: float
    renders: int
    passing: int
    f1_over: int
    f2_f3_lost: int
    median_f1_error_hz: float | None


def summarize_tilt(rows: Sequence[Mapping[str, Any]]) -> list[TiltSummary]:
    """Summarize the tilt sweep per tilt and pre-emphasis, in-domain renders only."""
    in_domain = [row for row in rows if row["inside_safe_domain"]]
    summaries = []
    for tilt_db in sorted({row["tilt_db"] for row in in_domain}):
        at_tilt = [row for row in in_domain if row["tilt_db"] == tilt_db]
        for index, value in enumerate(TILT_PRE_EMPHASIS_HZ):
            checks = []
            f1_errors = []
            f1_over = 0
            for row in at_tilt:
                errors = row["pre_emphasis"][index]["errors_hz"]
                checks.append(_within(errors, row["bounds_hz"]))
                if errors[0] is not None:
                    f1_errors.append(errors[0])
                    f1_over += abs(errors[0]) > row["bounds_hz"][0]
            summaries.append(
                TiltSummary(
                    tilt_db=tilt_db,
                    pre_emphasis_hz=value,
                    renders=len(at_tilt),
                    passing=sum(all(check) for check in checks),
                    f1_over=f1_over,
                    f2_f3_lost=sum(not all(check[1:]) for check in checks),
                    median_f1_error_hz=(
                        round(statistics.median(f1_errors), 2) if f1_errors else None
                    ),
                )
            )
    return summaries


def run_survey(renders: Sequence[tuple[float, Tract]]) -> dict[str, Any]:
    """Survey every render, sweep the source tilt, and return the rows with provenance."""
    rows = [survey_render(f0_hz, tract) for f0_hz, tract in renders]
    tilt_rows = [
        survey_tilt_render(f0_hz, tract, tilt_db)
        for tilt_db in TILT_SWEEP_DB
        for f0_hz, tract in renders
    ]
    return {
        "generated_at": now_utc().isoformat(),
        "git": git_metadata(),
        "environment": environment_metadata(),
        "analysis_config": dataclasses.asdict(ANALYSIS_CONFIG),
        "sweep_values": SWEEP_VALUES,
        "tilt_sweep_db": TILT_SWEEP_DB,
        "tilt_pre_emphasis_hz": TILT_PRE_EMPHASIS_HZ,
        "rows": rows,
        "tilt_rows": tilt_rows,
    }


def _fmt(value: float | None, signed: bool = False) -> str:
    if value is None:
        return "-"
    return f"{value:+.1f}" if signed else f"{value:g}"


def _errors_cell(errors: Sequence[float | None]) -> str:
    return " / ".join(_fmt(error, signed=True) for error in errors)


def _table_row(cells: Sequence[str]) -> str:
    return "| " + " | ".join(cells) + " |"


def render_parameter_table(rows: Sequence[Mapping[str, Any]]) -> str:
    """The table that names the setting explaining the bias."""
    summaries = summarize(rows)
    winner = explaining_parameter(summaries)
    lines = [
        _table_row(
            [
                "Setting",
                "Biased renders",
                "Fixed by its best value",
                "Median F1 reduction (Hz)",
                "Values that fix every biased render",
            ]
        ),
        _table_row(["---", "---:", "---:", "---:", "---"]),
    ]
    for summary in summaries:
        lines.append(
            _table_row(
                [
                    summary.parameter,
                    str(summary.biased_renders),
                    str(summary.renders_fixed),
                    _fmt(summary.median_f1_reduction_hz),
                    ", ".join(_fmt(value) for value in summary.values_fixing_all) or "none",
                ]
            )
        )
    lines.append("")
    if winner is None:
        lines.append("No single setting brings a biased render inside all three bounds.")
    else:
        lines.append(f"Setting that explains the bias: {winner}.")
    return "\n".join(lines) + "\n"


def render_best_values_table(rows: Sequence[Mapping[str, Any]]) -> str:
    """Per render: production errors and each setting's best value with its F1 error."""
    header = ["Render", "Safe domain", "Ceiling", "Production F1 / F2 / F3 error"]
    header += [f"Best {name}: F1 error" for name in PARAMETERS]
    lines = [_table_row(header), _table_row(["---"] * len(header))]
    for row in rows:
        cells = [
            row["label"],
            "yes" if row["inside_safe_domain"] else "no",
            _fmt(row["production"][CEILING]),
            _errors_cell(production_errors(row)),
        ]
        for effect in parameter_effects(row):
            if effect.best_value is None:
                cells.append("none keeps F2/F3")
            else:
                error = _fmt(effect.best_f1_error_hz, signed=True)
                verdict = "pass" if effect.passes else "fail"
                cells.append(f"{_fmt(effect.best_value)}: {error} ({verdict})")
        lines.append(_table_row(cells))
    return "\n".join(lines) + "\n"


def render_sweep_tables(rows: Sequence[Mapping[str, Any]]) -> str:
    """Every swept value's F1 / F2 / F3 error, one table per setting."""
    sections = []
    for name in PARAMETERS:
        values = SWEEP_VALUES[name]
        lines = [
            f"### {name}",
            "",
            _table_row(["Render", *(_fmt(value) for value in values)]),
            _table_row(["---"] * (len(values) + 1)),
        ]
        for row in rows:
            by_value = {point["value"]: point["errors_hz"] for point in row["sweeps"][name]}
            lines.append(
                _table_row([row["label"], *(_errors_cell(by_value[value]) for value in values)])
            )
        sections.append("\n".join(lines) + "\n")
    return "\n".join(sections)


def render_tilt_table(rows: Sequence[Mapping[str, Any]]) -> str:
    """Per source tilt and pre-emphasis: how many in-domain renders pass."""
    lines = [
        _table_row(
            [
                "Tilt (dB)",
                "Pre-emphasis (Hz)",
                "In-domain renders",
                "Pass F1-F3",
                "F1 over bound",
                "F2/F3 lost",
                "Median F1 error (Hz)",
            ]
        ),
        _table_row(["---:"] * 7),
    ]
    for summary in summarize_tilt(rows):
        lines.append(
            _table_row(
                [
                    _fmt(summary.tilt_db),
                    _fmt(summary.pre_emphasis_hz),
                    str(summary.renders),
                    str(summary.passing),
                    str(summary.f1_over),
                    str(summary.f2_f3_lost),
                    _fmt(summary.median_f1_error_hz, signed=True),
                ]
            )
        )
    return "\n".join(lines) + "\n"


def render_tilt_sweep_tables(rows: Sequence[Mapping[str, Any]]) -> str:
    """Every tilt render's F1 / F2 / F3 error at each pre-emphasis, one table per tilt."""
    sections = []
    for tilt_db in sorted({row["tilt_db"] for row in rows}):
        lines = [
            f"### Tilt {_fmt(tilt_db)} dB",
            "",
            _table_row(
                ["Render", "Safe domain", "Ceiling", *(_fmt(v) for v in TILT_PRE_EMPHASIS_HZ)]
            ),
            _table_row(["---"] * (len(TILT_PRE_EMPHASIS_HZ) + 3)),
        ]
        for row in rows:
            if row["tilt_db"] != tilt_db:
                continue
            lines.append(
                _table_row(
                    [
                        row["label"],
                        "yes" if row["inside_safe_domain"] else "no",
                        _fmt(row["ceiling_hz"]),
                        *(_errors_cell(point["errors_hz"]) for point in row["pre_emphasis"]),
                    ]
                )
            )
        sections.append("\n".join(lines) + "\n")
    return "\n".join(sections)


def render_survey_markdown(survey: Mapping[str, Any]) -> str:
    rows: list[Mapping[str, Any]] = survey["rows"]
    git = survey["git"]
    return "\n".join(
        [
            "# F1 bias survey",
            "",
            f"- Commit: `{git['sha']}` ({git['branch']}, dirty: {git['dirty']})",
            f"- Generated: {survey['generated_at']}",
            "- Errors are measured whole-recording median minus the rendered target, in Hz.",
            "  Production points use the analyzer's Rust fit. Experimental points use Praat "
            "with one setting varied from the corridor ceiling, 5 formants, a 25 ms window "
            "and 50 Hz pre-emphasis.",
            "- A best value is the swept value with the smallest |F1 error| that keeps F2 and F3 "
            "inside their bounds; pass means F1 is inside its bound there too.",
            "",
            "## Which setting explains the bias",
            "",
            render_parameter_table(rows),
            "## Best value per render",
            "",
            render_best_values_table(rows),
            "## Full sweeps (F1 / F2 / F3 error)",
            "",
            render_sweep_tables(rows),
            "## Source tilt sweep",
            "",
            "Every survey render re-rendered at each source tilt (klattwerk TL) and measured "
            "at the production ceiling for that render. Counts cover renders inside the anchor "
            "safe domain.",
            "",
            render_tilt_table(survey["tilt_rows"]),
            render_tilt_sweep_tables(survey["tilt_rows"]),
        ]
    )


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help=f"Directory for survey.json and survey.md (default: under {SURVEY_DIR}).",
    )
    parser.add_argument(
        "--pre-emphasis-trial",
        type=float,
        default=None,
        metavar="HZ",
        help="Run one benchmark leg at this Burg pre-emphasis instead of the survey.",
    )
    parser.add_argument("--suite", default="sustained-vowel", help="Trial suite.")
    parser.add_argument(
        "--corridor", choices=corridor_choices(), default="off", help="Trial corridor leg."
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    args = _parse_args(argv)
    if args.pre_emphasis_trial is not None:
        run_dir = f1_bias_trial.pre_emphasis_trial(
            args.pre_emphasis_trial, args.suite, args.corridor
        )
        sys.stdout.write(f"{run_dir}\n")
        return
    survey = run_survey(survey_renders())
    output_dir = args.output_dir or (
        SURVEY_DIR / f"{timestamp_slug()}-{survey['git']['short_sha']}"
    )
    write_json(output_dir / "survey.json", survey)
    (output_dir / "survey.md").write_text(render_survey_markdown(survey))
    sys.stdout.write(f"{output_dir}\n")


if __name__ == "__main__":
    main()
