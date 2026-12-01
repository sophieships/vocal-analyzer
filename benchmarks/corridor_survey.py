"""Survey the corridor ceiling search over the 66-WAV corpus of an earlier ceiling probe.

The benchmark legs report formant metrics, not which ceiling the corridor
search chose or how that choice moved each formant. This survey records, for
every entry, the heuristic (corridor-off) ceiling and the corridor ceiling, the
whole-recording F1-F3 at each, the search's own diagnostics, and the signed
error against the known formant targets of the KlattGrid synthetic anchors.
``compare`` joins two surveys (for example clean ``main`` and a corridor change
branch) into the ceiling-selection change table. The survey is evidence for a
pull request, not a gate: nothing here passes or fails.

Corpus provenance: an earlier change ran an uncommitted probe over every WAV under
``benchmarks/.cache/normalized/`` after downloading the gold-standard suite,
the public-seed robustness subset and the sustained-vowel suite (49 + 7 + 10 =
66 files). ``SURVEY_CORPUS`` names those three manifests. The SPAA vowels
appear twice, once per suite, as they did in that probe.

The pitch and voicing analysis uses the pinned benchmark configuration
(``BENCHMARK_ANALYSIS_CONFIG``), the same one the corridor-on leg uses, so the
survey's corridor ceilings match that leg. That probe used plain
``extract_pitch`` defaults, so its per-file ceilings are not directly
comparable with this survey's.
"""

from __future__ import annotations

import argparse
import dataclasses
import inspect
import json
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import parselmouth

from benchmarks.models import CorpusEntry
from benchmarks.normalize import normalize_manifest
from benchmarks.reporting import (
    environment_metadata,
    git_metadata,
    now_utc,
    timestamp_slug,
    write_json,
)
from benchmarks.run import BENCHMARK_ANALYSIS_CONFIG
from benchmarks.suites import manifest_for_subset
from benchmarks.transfer import hash_file
from vocal_analyzer.benchmark_reader.paths import ARTIFACTS_DIR
from vocal_analyzer.engine.analyzer import prepare_analysis_workspace
from vocal_analyzer.engine.audio import (
    AudioLoadError,
    AudioTooShortError,
    UnusableAudioError,
    load_audio,
)
from vocal_analyzer.engine.formant_analysis import (
    PreparedFormantAnalysis,
    _CorridorSelection,
    _select_formant_analysis_corridor,
    prepare_formant_analysis,
)
from vocal_analyzer.engine.formants import extract_whole_recording_formants
from vocal_analyzer.engine.pitch import VoicedFrameInfo

SURVEY_CORPUS: tuple[tuple[str, str], ...] = (
    ("gold-standard", "all"),
    ("public-seed", "robustness"),
    ("sustained-vowel", "all"),
)
SURVEY_DIR = ARTIFACTS_DIR / "corridor-survey"
FORMANT_KEYS = ("f1", "f2", "f3")
SYNTHETIC_TRUTH_KIND = "project_generated_synthetic_formants"
# The analyzer relies on prepare_formant_analysis's default; the survey searches with the same.
MAX_NUMBER_OF_FORMANTS: int = (
    inspect.signature(prepare_formant_analysis).parameters["max_number_of_formants"].default
)


@dataclass(frozen=True)
class SurveyTarget:
    """One corpus WAV and the manifest entry it came from."""

    suite: str
    entry: CorpusEntry
    path: Path


def corpus_targets() -> list[SurveyTarget]:
    """Download and normalize the survey corpus, returning one target per WAV."""
    targets: list[SurveyTarget] = []
    for suite, subset in SURVEY_CORPUS:
        manifest = manifest_for_subset(suite, subset)
        normalized = normalize_manifest(manifest)
        targets.extend(
            SurveyTarget(suite=suite, entry=entry, path=Path(normalized[entry.entry_id]))
            for entry in manifest.entries
        )
    return targets


def truth_formants(entry: CorpusEntry) -> dict[str, float] | None:
    """Return the entry's true F1-F3 in Hz, or None when it has no ground truth.

    Only the KlattGrid synthetic anchors have ground truth. The SPAA vowels also
    carry expected formants, but those are pinned corridor-off benchmark output
    (reproducibility anchors), so an error against them would only restate the
    heuristic-versus-corridor difference.
    """
    source: Mapping[str, Any] = entry.reference_source or {}
    if source.get("kind") != SYNTHETIC_TRUTH_KIND:
        return None
    return {key: float(source["formants_hz"][key]) for key in FORMANT_KEYS}


def _measure(
    voiced_info: VoicedFrameInfo,
    analysis: PreparedFormantAnalysis,
    truth: Mapping[str, float] | None,
) -> dict[str, Any]:
    whole = extract_whole_recording_formants(voiced_info, analysis=analysis)
    measured = {"f1": whole.f1_median, "f2": whole.f2_median, "f3": whole.f3_median}
    row: dict[str, Any] = {"ceiling_hz": analysis.formant_ceiling_hz, **measured}
    if truth is not None:
        signed = {key: round(measured[key] - truth[key], 1) for key in FORMANT_KEYS}
        row["signed_error_hz"] = signed
        row["abs_error_sum_hz"] = round(sum(abs(value) for value in signed.values()), 1)
    return row


def _selection_diagnostics(selection: _CorridorSelection) -> dict[str, Any]:
    """Return the search result's scalar fields other than the chosen ceiling.

    The search reports its own cost terms; reading them generically keeps the
    survey in step with whatever the search records.
    """
    diagnostics: dict[str, Any] = {}
    for field in dataclasses.fields(selection):
        value = getattr(selection, field.name)
        if field.name != "formant_ceiling_hz" and isinstance(value, (int, float)):
            diagnostics[field.name] = value
    return diagnostics


def survey_target(target: SurveyTarget) -> dict[str, Any]:
    """Measure the heuristic and corridor ceilings for one WAV."""
    truth = truth_formants(target.entry)
    row: dict[str, Any] = {
        "suite": target.suite,
        "entry_id": target.entry.entry_id,
        "dataset": target.entry.dataset,
        "path": str(target.path),
        "audio_sha256": hash_file(target.path, "sha256"),
        "truth_hz": truth,
    }
    workspace = prepare_analysis_workspace(
        load_audio(target.path), BENCHMARK_ANALYSIS_CONFIG, file_path=str(target.path)
    )
    if workspace.formant_analysis is None:
        raise UnusableAudioError("Sample rate is below the formant analysis minimum.")
    voiced_info = workspace.voiced_info
    row["voiced_frames"] = len(voiced_info.voiced_times)
    row["heuristic"] = _measure(voiced_info, workspace.formant_analysis, truth)

    selection = (
        _select_formant_analysis_corridor(
            workspace.sound,
            voiced_info.voiced_times,
            max_number_of_formants=MAX_NUMBER_OF_FORMANTS,
        )
        if len(voiced_info.voiced_times) >= 2
        else None
    )
    if selection is None:
        # Production falls back to the heuristic ceiling in this case.
        row["corridor"] = None
        return row
    corridor = _measure(
        voiced_info,
        PreparedFormantAnalysis(
            formant=selection.formant,
            formant_ceiling_hz=selection.formant_ceiling_hz,
        ),
        truth,
    )
    corridor["diagnostics"] = _selection_diagnostics(selection)
    row["corridor"] = corridor
    return row


def _effective(row: Mapping[str, Any]) -> Mapping[str, Any]:
    """Return the measurement production reports: corridor, else the heuristic fallback."""
    corridor = row.get("corridor")
    return corridor if isinstance(corridor, Mapping) else row["heuristic"]


def _error_totals(rows: Sequence[Mapping[str, Any]], mode: str) -> dict[str, float]:
    """Sum |F1|+|F2|+|F3| error per dataset over entries that have ground truth."""
    totals: dict[str, float] = {}
    for row in rows:
        measured = row["heuristic"] if mode == "heuristic" else _effective(row)
        error = measured.get("abs_error_sum_hz")
        if isinstance(error, (int, float)):
            dataset = str(row["dataset"])
            totals[dataset] = round(totals.get(dataset, 0.0) + float(error), 1)
    return totals


def run_survey(targets: Sequence[SurveyTarget]) -> dict[str, Any]:
    """Survey every target and return the rows, failures and provenance."""
    rows: list[dict[str, Any]] = []
    failures: list[dict[str, str]] = []
    for target in targets:
        try:
            rows.append(survey_target(target))
        except (
            AudioLoadError,
            AudioTooShortError,
            UnusableAudioError,
            parselmouth.PraatError,
        ) as exc:
            failures.append(
                {
                    "suite": target.suite,
                    "entry_id": target.entry.entry_id,
                    "error_type": type(exc).__name__,
                    "error": str(exc),
                }
            )
    return {
        "generated_at": now_utc().isoformat(),
        "git": git_metadata(),
        "environment": environment_metadata(),
        "analysis_config": dataclasses.asdict(BENCHMARK_ANALYSIS_CONFIG),
        "corpus": [
            {
                "suite": suite,
                "subset": subset,
                "manifest_version": manifest.version,
                "entry_count": len(manifest.entries),
            }
            for suite, subset in SURVEY_CORPUS
            for manifest in (manifest_for_subset(suite, subset),)
        ],
        "rows": rows,
        "failures": failures,
        "summary": {
            "entries": len(rows),
            "failures": len(failures),
            "corridor_fallbacks": sum(1 for row in rows if row["corridor"] is None),
            "corridor_differs_from_heuristic": sum(
                1 for row in rows if _effective(row)["ceiling_hz"] != row["heuristic"]["ceiling_hz"]
            ),
            "abs_error_sum_hz_by_dataset": {
                "heuristic": _error_totals(rows, "heuristic"),
                "corridor": _error_totals(rows, "corridor"),
            },
        },
    }


def _fmt(value: object) -> str:
    if value is None:
        return "-"
    if isinstance(value, float):
        return f"{value:.1f}" if value != int(value) else f"{value:.0f}"
    return str(value)


def _table_row(cells: Sequence[str]) -> str:
    return "| " + " | ".join(cells) + " |"


def _formants_cell(measured: Mapping[str, Any]) -> str:
    return " / ".join(_fmt(measured[key]) for key in FORMANT_KEYS)


def _error_cell(measured: Mapping[str, Any]) -> str:
    signed = measured.get("signed_error_hz")
    if not isinstance(signed, Mapping):
        return "-"
    return " / ".join(f"{signed[key]:+.0f}" for key in FORMANT_KEYS)


def render_survey_markdown(survey: Mapping[str, Any]) -> str:
    """Render one survey as a per-entry Markdown table."""
    rows: list[Mapping[str, Any]] = survey["rows"]
    diagnostic_names = sorted(
        {
            name
            for row in rows
            if isinstance(row["corridor"], Mapping)
            for name in row["corridor"]["diagnostics"]
        }
    )
    git = survey["git"]
    summary = survey["summary"]
    lines = [
        "# Corridor ceiling survey",
        "",
        f"- Commit: `{git['sha']}` ({git['branch']}, dirty: {git['dirty']})",
        f"- Generated: {survey['generated_at']}",
        f"- Entries: {summary['entries']}, failures: {summary['failures']}, "
        f"corridor fallbacks: {summary['corridor_fallbacks']}",
        f"- Corridor ceiling differs from the heuristic ceiling: "
        f"{summary['corridor_differs_from_heuristic']}",
        "",
        "Formants are whole-recording medians in Hz (F1 / F2 / F3). Errors are "
        "measured minus the KlattGrid target.",
        "",
        _table_row(
            [
                "Suite",
                "Entry",
                "Heuristic ceiling",
                "Corridor ceiling",
                "Corridor F1 / F2 / F3",
                "Signed error",
                *diagnostic_names,
            ]
        ),
        _table_row(["---"] * (6 + len(diagnostic_names))),
    ]
    for row in rows:
        effective = _effective(row)
        corridor = row["corridor"]
        diagnostics = corridor["diagnostics"] if isinstance(corridor, Mapping) else {}
        lines.append(
            _table_row(
                [
                    row["suite"],
                    row["entry_id"],
                    _fmt(row["heuristic"]["ceiling_hz"]),
                    _fmt(corridor["ceiling_hz"]) if isinstance(corridor, Mapping) else "fallback",
                    _formants_cell(effective),
                    _error_cell(effective),
                    *(_fmt(diagnostics.get(name)) for name in diagnostic_names),
                ]
            )
        )
    lines += ["", "## Summed |F1|+|F2|+|F3| error by dataset (Hz)", ""]
    lines += ["| Dataset | Heuristic | Corridor |", "|---|---|---|"]
    totals = summary["abs_error_sum_hz_by_dataset"]
    for dataset in sorted(totals["corridor"]):
        lines.append(
            f"| {dataset} | {_fmt(totals['heuristic'].get(dataset))} "
            f"| {_fmt(totals['corridor'][dataset])} |"
        )
    return "\n".join(lines) + "\n"


def compare_surveys(before: Mapping[str, Any], after: Mapping[str, Any]) -> dict[str, Any]:
    """Join two surveys by entry and list the entries whose corridor ceiling changed."""
    before_rows = {(row["suite"], row["entry_id"]): row for row in before["rows"]}
    after_rows = {(row["suite"], row["entry_id"]): row for row in after["rows"]}
    shared = [key for key in before_rows if key in after_rows]
    changes: list[dict[str, Any]] = []
    audio_mismatches: list[str] = []
    for key in shared:
        old_row, new_row = before_rows[key], after_rows[key]
        if old_row["audio_sha256"] != new_row["audio_sha256"]:
            audio_mismatches.append(f"{key[0]}:{key[1]}")
        old, new = _effective(old_row), _effective(new_row)
        if old["ceiling_hz"] == new["ceiling_hz"]:
            continue
        change: dict[str, Any] = {
            "suite": key[0],
            "entry_id": key[1],
            "before": old,
            "after": new,
        }
        old_error, new_error = old.get("abs_error_sum_hz"), new.get("abs_error_sum_hz")
        if isinstance(old_error, (int, float)) and isinstance(new_error, (int, float)):
            if new_error < old_error:
                change["direction"] = "closer"
            elif new_error > old_error:
                change["direction"] = "farther"
            else:
                change["direction"] = "same"
        changes.append(change)
    return {
        "before_git": before["git"],
        "after_git": after["git"],
        "entries_compared": len(shared),
        "only_before": sorted(f"{s}:{e}" for s, e in before_rows.keys() - after_rows.keys()),
        "only_after": sorted(f"{s}:{e}" for s, e in after_rows.keys() - before_rows.keys()),
        "audio_mismatches": audio_mismatches,
        "changed_ceilings": changes,
        # Totals over the shared entries only, so an entry that failed on one
        # side cannot make that side look more accurate.
        "abs_error_sum_hz_by_dataset": {
            "before": _error_totals([before_rows[key] for key in shared], "corridor"),
            "after": _error_totals([after_rows[key] for key in shared], "corridor"),
        },
    }


def render_comparison_markdown(comparison: Mapping[str, Any]) -> str:
    """Render the ceiling-selection change table."""
    changes: list[Mapping[str, Any]] = comparison["changed_ceilings"]
    before_git, after_git = comparison["before_git"], comparison["after_git"]
    lines = [
        "# Corridor ceiling survey comparison",
        "",
        f"- Before: `{before_git['sha']}` ({before_git['branch']})",
        f"- After: `{after_git['sha']}` ({after_git['branch']})",
        f"- Corridor ceiling changed on {len(changes)} of {comparison['entries_compared']} entries",
    ]
    for label in ("only_before", "only_after", "audio_mismatches"):
        if comparison[label]:
            lines.append(f"- {label}: {', '.join(comparison[label])}")
    lines += [
        "",
        "| Suite | Entry | Ceiling | F1 / F2 / F3 before | F1 / F2 / F3 after "
        "| Signed error before | Signed error after | Direction |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for change in changes:
        old: Mapping[str, Any] = change["before"]
        new: Mapping[str, Any] = change["after"]
        lines.append(
            f"| {change['suite']} | {change['entry_id']} "
            f"| {_fmt(old['ceiling_hz'])} -> {_fmt(new['ceiling_hz'])} "
            f"| {_formants_cell(old)} | {_formants_cell(new)} "
            f"| {_error_cell(old)} | {_error_cell(new)} | {change.get('direction', '-')} |"
        )
    totals = comparison["abs_error_sum_hz_by_dataset"]
    lines += ["", "## Summed |F1|+|F2|+|F3| error by dataset (Hz)", ""]
    lines += ["| Dataset | Before | After |", "|---|---|---|"]
    for dataset in sorted(totals["after"]):
        lines.append(
            f"| {dataset} | {_fmt(totals['before'].get(dataset))} "
            f"| {_fmt(totals['after'][dataset])} |"
        )
    return "\n".join(lines) + "\n"


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="Survey the corpus on the current checkout.")
    run.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help=f"Directory for survey.json and survey.md (default: under {SURVEY_DIR}).",
    )
    compare = commands.add_parser("compare", help="Compare two survey.json files.")
    compare.add_argument("before", type=Path)
    compare.add_argument("after", type=Path)
    compare.add_argument(
        "--output-dir",
        type=Path,
        required=True,
        help="Directory for comparison.json and comparison.md.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    args = _parse_args(argv)
    if args.command == "run":
        survey = run_survey(corpus_targets())
        output_dir = args.output_dir or (
            SURVEY_DIR / f"{timestamp_slug()}-{survey['git']['short_sha']}"
        )
        write_json(output_dir / "survey.json", survey)
        (output_dir / "survey.md").write_text(render_survey_markdown(survey))
    else:
        comparison = compare_surveys(
            json.loads(args.before.read_text()), json.loads(args.after.read_text())
        )
        output_dir = args.output_dir
        write_json(output_dir / "comparison.json", comparison)
        (output_dir / "comparison.md").write_text(render_comparison_markdown(comparison))
    sys.stdout.write(f"{output_dir}\n")


if __name__ == "__main__":
    main()
