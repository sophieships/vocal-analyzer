"""Survey which Burg setting explains the positive F1 bias on klattwerk sketches (#750).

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
round-trip bounds on the most biased renders. The survey is evidence for #750,
not a gate, and it changes no analyzer default.
"""

from __future__ import annotations

import argparse
import dataclasses
import statistics
import sys
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from benchmarks.compare import comparison_tolerances
from benchmarks.paths import ARTIFACTS_DIR
from benchmarks.reporting import (
    environment_metadata,
    git_metadata,
    now_utc,
    timestamp_slug,
    write_json,
)
from vocal_analyzer.engine.analyzer import (
    AnalysisConfig,
    AnalysisWorkspace,
    prepare_analysis_workspace,
)
from vocal_analyzer.engine.audio import load_audio
from vocal_analyzer.engine.formant_analysis import (
    CORRIDOR_CEILINGS_HZ,
    PreparedFormantAnalysis,
)
from vocal_analyzer.engine.formants import extract_whole_recording_formants
from vocal_analyzer.synthesis import render_sketch, sketch_from_targets

SURVEY_DIR = ARTIFACTS_DIR / "f1-bias-survey"
ANALYSIS_CONFIG = AnalysisConfig(enable_voice_quality_perception=False)
SKETCH_DURATION_S = 1.5
F0_SWEEP_HZ = (80.0, 110.0, 140.0, 170.0, 200.0, 230.0)

CEILING = "ceiling_hz"
FORMANT_COUNT = "max_number_of_formants"
WINDOW = "window_length_s"
PRE_EMPHASIS = "pre_emphasis_from_hz"
PARAMETERS = (CEILING, FORMANT_COUNT, WINDOW, PRE_EMPHASIS)
# Praat's to_formant_burg defaults, which prepare_formant_analysis does not
# override. The production ceiling is whatever the corridor search selects.
BURG_DEFAULTS: dict[str, float] = {FORMANT_COUNT: 5.0, WINDOW: 0.025, PRE_EMPHASIS: 50.0}
SWEEP_VALUES: dict[str, tuple[float, ...]] = {
    CEILING: tuple(float(ceiling) for ceiling in CORRIDOR_CEILINGS_HZ),
    FORMANT_COUNT: (4.5, 5.0, 5.5, 6.0),
    WINDOW: (0.015, 0.025, 0.035, 0.05),
    PRE_EMPHASIS: (25.0, 50.0, 100.0, 200.0, 400.0, 800.0, 1600.0),
}
_BURG_KEYWORDS = {
    CEILING: "maximum_formant",
    FORMANT_COUNT: "max_number_of_formants",
    WINDOW: "window_length",
    PRE_EMPHASIS: "pre_emphasis_from",
}


@dataclass(frozen=True)
class Tract:
    """One klattwerk sketch target: tube dispersion and vowel."""

    dispersion_hz: float
    vowel: str


BIAS_CASES: tuple[tuple[float, Tract], ...] = (
    (165.0, Tract(1150.0, "i")),
    (165.0, Tract(1150.0, "u")),
    (220.0, Tract(1050.0, "a")),
)


def render_label(f0_hz: float, tract: Tract) -> str:
    return f"{f0_hz:g}/{tract.dispersion_hz:g}/{tract.vowel}"


def survey_renders() -> list[tuple[float, Tract]]:
    """Each bias case at its own F0, then its tract across ``F0_SWEEP_HZ``."""
    renders = list(BIAS_CASES)
    for _, tract in BIAS_CASES:
        renders.extend((f0, tract) for f0 in F0_SWEEP_HZ)
    return renders


def _analysis_workspace(f0_hz: float, tract: Tract) -> tuple[tuple[float, ...], AnalysisWorkspace]:
    params = sketch_from_targets(
        {"low": f0_hz, "high": f0_hz},
        {"low": tract.dispersion_hz, "high": tract.dispersion_hz},
        vowel=tract.vowel,
        duration_s=SKETCH_DURATION_S,
    )
    with tempfile.TemporaryDirectory() as directory:
        wav = Path(directory) / "sketch.wav"
        wav.write_bytes(render_sketch(params))
        workspace = prepare_analysis_workspace(load_audio(wav), ANALYSIS_CONFIG, file_path=str(wav))
    return params.formants_hz[:3], workspace


def _errors(
    workspace: AnalysisWorkspace, targets: Sequence[float], settings: Mapping[str, float]
) -> list[float | None]:
    formant = workspace.sound.to_formant_burg(
        **{_BURG_KEYWORDS[name]: value for name, value in settings.items()}
    )
    whole = extract_whole_recording_formants(
        workspace.voiced_info,
        analysis=PreparedFormantAnalysis(formant=formant, formant_ceiling_hz=settings[CEILING]),
    )
    measured = (whole.f1_median, whole.f2_median, whole.f3_median)
    return [
        round(value - target, 2) if value > 0 else None
        for value, target in zip(measured, targets, strict=True)
    ]


def survey_render(f0_hz: float, tract: Tract) -> dict[str, Any]:
    """Render one sketch and sweep each Burg setting one at a time from production."""
    targets, workspace = _analysis_workspace(f0_hz, tract)
    assert workspace.formant_analysis is not None
    tolerances = comparison_tolerances("klattwerk-anchors")
    production = {CEILING: workspace.formant_analysis.formant_ceiling_hz, **BURG_DEFAULTS}
    return {
        "label": render_label(f0_hz, tract),
        "f0_hz": f0_hz,
        "measured_f0_hz": workspace.pitch_result.median,
        "dispersion_hz": tract.dispersion_hz,
        "vowel": tract.vowel,
        "targets_hz": [round(target, 2) for target in targets],
        "bounds_hz": [
            tolerances[f"formants.f{index}_median"].allowed_delta(target)
            for index, target in enumerate(targets, start=1)
        ],
        "inside_safe_domain": targets[0] >= max(250.0, 2.5 * f0_hz),
        "production": production,
        "sweeps": {
            name: [
                {
                    "value": value,
                    "errors_hz": _errors(workspace, targets, {**production, name: value}),
                }
                for value in SWEEP_VALUES[name]
            ]
            for name in PARAMETERS
        },
    }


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


def run_survey(renders: Sequence[tuple[float, Tract]]) -> dict[str, Any]:
    """Survey every render and return the rows with provenance."""
    rows = [survey_render(f0_hz, tract) for f0_hz, tract in renders]
    return {
        "generated_at": now_utc().isoformat(),
        "git": git_metadata(),
        "environment": environment_metadata(),
        "analysis_config": dataclasses.asdict(ANALYSIS_CONFIG),
        "sweep_values": SWEEP_VALUES,
        "rows": rows,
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


def render_survey_markdown(survey: Mapping[str, Any]) -> str:
    rows: list[Mapping[str, Any]] = survey["rows"]
    git = survey["git"]
    return "\n".join(
        [
            "# F1 bias survey (#750)",
            "",
            f"- Commit: `{git['sha']}` ({git['branch']}, dirty: {git['dirty']})",
            f"- Generated: {survey['generated_at']}",
            "- Errors are measured whole-recording median minus the rendered target, in Hz.",
            "  Each setting is swept alone; the others stay at production (corridor ceiling, "
            "5 formants, 25 ms window, 50 Hz pre-emphasis).",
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
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    args = _parse_args(argv)
    survey = run_survey(survey_renders())
    output_dir = args.output_dir or (
        SURVEY_DIR / f"{timestamp_slug()}-{survey['git']['short_sha']}"
    )
    write_json(output_dir / "survey.json", survey)
    (output_dir / "survey.md").write_text(render_survey_markdown(survey))
    sys.stdout.write(f"{output_dir}\n")


if __name__ == "__main__":
    main()
