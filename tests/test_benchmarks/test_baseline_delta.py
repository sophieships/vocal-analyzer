"""Tests for the baseline-delta changelog generator."""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import cast

import pytest

from benchmarks import baseline_delta
from benchmarks.models import BenchmarkResultRow


def _write_blessed_baseline(root: Path, baseline_name: str, rows: list[BenchmarkResultRow]) -> None:
    baseline_dir = root / baseline_name
    baseline_dir.mkdir(parents=True)
    (baseline_dir / "results.json").write_text(json.dumps(rows, indent=2, sort_keys=True) + "\n")


def _row(
    entry_id: str,
    *,
    pitch_mean: float = 120.0,
    pitch_median: float = 118.0,
    pitch_label: str = "androgynous",
    result: dict[str, object] | None = None,
) -> BenchmarkResultRow:
    return cast(
        BenchmarkResultRow,
        {
            "entry_id": entry_id,
            "dataset": "public_seed",
            "bucket": "regression_baseline",
            "speaker_id": "speaker-1",
            "source_kind": "public",
            "analysis_path": f"/tmp/{entry_id}.wav",
            "analysis_modes": ["whole_recording"],
            "metadata": {
                "tags": [],
                "relation_group": None,
                "relation_role": None,
            },
            "classifications": {"pitch": pitch_label},
            "summary": "",
            "insight_count": 0,
            "result": result
            if result is not None
            else {
                "pitch": {
                    "mean": pitch_mean,
                    "median": pitch_median,
                    "min": 90.0,
                    "max": 180.0,
                    "std_dev": 20.0,
                    "range": 90.0,
                    "percentage_voiced": 0.8,
                },
            },
        },
    )


def _metric_row(markdown: str, metric_path: str) -> str | None:
    needle = f"`{metric_path}`"
    for line in markdown.splitlines():
        if line.startswith("| " + needle):
            return line
    return None


def _row_cells(line: str) -> list[str]:
    """Split a Markdown table row into trimmed cell text."""
    return [cell.strip() for cell in line.strip("|").split("|")]


def _classification_flip_row(
    markdown: str, entry_id: str, metric_name: str
) -> str | None:
    needle_prefix = f"| `{entry_id}` | `{metric_name}` |"
    for line in markdown.splitlines():
        if line.startswith(needle_prefix):
            return line
    return None


def test_get_metric_returns_none_for_missing_key() -> None:
    row = _row("entry-1")
    assert baseline_delta._get_metric(row, "pitch.does_not_exist") is None


def test_get_metric_returns_none_for_non_dict_midway() -> None:
    row = _row("entry-1")
    # `pitch.mean` is a float, not a dict — walking past it must short-circuit.
    assert baseline_delta._get_metric(row, "pitch.mean.further") is None


def test_get_metric_returns_none_for_non_numeric_leaf() -> None:
    row = _row("entry-1", result={"pitch": {"label": "androgynous"}})
    assert baseline_delta._get_metric(row, "pitch.label") is None


def test_get_metric_returns_none_for_bool_leaf() -> None:
    row = _row("entry-1", result={"pitch": {"mean": True}})
    assert baseline_delta._get_metric(row, "pitch.mean") is None


def test_metric_shift_rows_skips_metric_when_either_side_is_missing() -> None:
    """If either row lacks the metric, that metric must drop out of the
    shift table — not silently contribute a zero or fabricate a value."""
    full_row = _row("entry-1", pitch_mean=120.0)
    sparse_row = _row("entry-1", result={"pitch": {"median": 118.0}})  # no "mean" key

    output = baseline_delta.render_delta(
        [full_row], [sparse_row], from_name="v1", to_name="v2"
    )

    assert _metric_row(output, "pitch.mean") is None


def test_render_delta_returns_empty_shift_for_identical_bundles() -> None:
    rows = [_row("entry-1"), _row("entry-2")]

    output = baseline_delta.render_delta(
        rows, list(rows), from_name="a", to_name="b"
    )

    assert "Entries in common: 2" in output
    assert "_None._" in output  # classification flips section
    # Parse the pitch.mean row rather than asserting exact whitespace.
    pitch_mean_row = _metric_row(output, "pitch.mean")
    assert pitch_mean_row is not None
    cells = _row_cells(pitch_mean_row)
    # Cells: metric, count, mean_delta, median_delta, max_abs.
    assert cells[1] == "2"
    assert float(cells[2]) == 0.0
    assert float(cells[3]) == 0.0
    assert float(cells[4]) == 0.0


def test_render_delta_is_deterministic() -> None:
    from_rows = [
        _row("entry-1", pitch_mean=120.0),
        _row("entry-2", pitch_mean=110.0),
        _row("entry-3", pitch_mean=130.0),
    ]
    to_rows = [
        _row("entry-1", pitch_mean=135.0),
        _row("entry-2", pitch_mean=112.0),
        _row("entry-3", pitch_mean=131.0),
    ]

    first = baseline_delta.render_delta(
        from_rows, to_rows, from_name="v1", to_name="v2"
    )
    random.Random(1234).shuffle(from_rows)
    random.Random(5678).shuffle(to_rows)
    second = baseline_delta.render_delta(
        from_rows, to_rows, from_name="v1", to_name="v2"
    )

    assert first == second


def test_render_delta_reports_metric_shift_and_classification_flip() -> None:
    from_rows = [_row("entry-1", pitch_mean=120.0, pitch_label="androgynous")]
    to_rows = [_row("entry-1", pitch_mean=140.0, pitch_label="feminine")]

    output = baseline_delta.render_delta(
        from_rows, to_rows, from_name="v1", to_name="v2"
    )

    pitch_mean_row = _metric_row(output, "pitch.mean")
    assert pitch_mean_row is not None
    cells = _row_cells(pitch_mean_row)
    assert cells[1] == "1"  # count
    assert float(cells[2]) == pytest.approx(20.0)  # mean delta
    assert float(cells[3]) == pytest.approx(20.0)  # median delta
    assert float(cells[4]) == pytest.approx(20.0)  # max abs

    flip_row = _classification_flip_row(output, "entry-1", "pitch")
    assert flip_row is not None
    flip_cells = _row_cells(flip_row)
    assert flip_cells[2] == "androgynous"
    assert flip_cells[3] == "feminine"


def test_render_delta_lists_entry_set_differences() -> None:
    from_rows = [_row("entry-1"), _row("entry-only-before")]
    to_rows = [_row("entry-1"), _row("entry-only-after")]

    output = baseline_delta.render_delta(
        from_rows, to_rows, from_name="v1", to_name="v2"
    )

    assert "Removed from `v2`:" in output
    assert "`entry-only-before`" in output
    assert "Added in `v2`:" in output
    assert "`entry-only-after`" in output


def test_infer_suite_name_routes_by_prefix() -> None:
    assert baseline_delta._infer_suite_name("public-seed-v14") == "public-seed"
    assert baseline_delta._infer_suite_name("sustained-vowel-v8") == "sustained-vowel"

    with pytest.raises(ValueError, match="Cannot infer suite"):
        baseline_delta._infer_suite_name("typo-v1")


def test_cli_writes_markdown_to_out_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    baselines_root = tmp_path / "baselines"
    monkeypatch.setattr(
        baseline_delta,
        "baseline_root",
        lambda _suite_name: baselines_root,
    )
    _write_blessed_baseline(baselines_root, "public-seed-v1", [_row("entry-1", pitch_mean=120.0)])
    _write_blessed_baseline(baselines_root, "public-seed-v2", [_row("entry-1", pitch_mean=135.0)])

    out = tmp_path / "delta.md"
    exit_code = baseline_delta.main(
        ["public-seed-v1", "public-seed-v2", "--out", str(out)]
    )

    assert exit_code == 0
    markdown = out.read_text()
    assert markdown.startswith("# Baseline delta: `public-seed-v1` → `public-seed-v2`")
    assert "+15.00" in markdown


def test_cli_rejects_cross_suite_diff_without_suite_override(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(baseline_delta, "baseline_root", lambda _suite_name: tmp_path)

    with pytest.raises(SystemExit, match="Cannot diff baselines across suites"):
        baseline_delta.main(["public-seed-v1", "sustained-vowel-v8"])


def test_cli_reports_clean_error_for_missing_baseline_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A missing results.json must surface as SystemExit with the path,
    not a raw FileNotFoundError traceback."""
    monkeypatch.setattr(baseline_delta, "baseline_root", lambda _suite_name: tmp_path)

    with pytest.raises(SystemExit, match=r"results\.json"):
        baseline_delta.main(["public-seed-v1", "public-seed-v2"])


def test_cli_rejects_malformed_baseline_payload_shape(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A baseline file containing a non-list JSON payload must produce a
    SystemExit naming the file, not an obscure downstream KeyError."""
    baselines_root = tmp_path / "baselines"
    monkeypatch.setattr(
        baseline_delta,
        "baseline_root",
        lambda _suite_name: baselines_root,
    )
    for name in ("public-seed-v1", "public-seed-v2"):
        baseline_dir = baselines_root / name
        baseline_dir.mkdir(parents=True)
        (baseline_dir / "results.json").write_text('{"not": "a list"}')

    with pytest.raises(SystemExit, match="must be a JSON list"):
        baseline_delta.main(["public-seed-v1", "public-seed-v2"])


def test_cli_explicit_suite_override_permits_mismatched_names(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    baselines_root = tmp_path / "baselines"
    monkeypatch.setattr(
        baseline_delta,
        "baseline_root",
        lambda _suite_name: baselines_root,
    )
    _write_blessed_baseline(baselines_root, "custom-a", [_row("entry-1")])
    _write_blessed_baseline(baselines_root, "custom-b", [_row("entry-1")])

    exit_code = baseline_delta.main(
        ["custom-a", "custom-b", "--suite", "public-seed", "--out", str(tmp_path / "d.md")]
    )

    assert exit_code == 0
