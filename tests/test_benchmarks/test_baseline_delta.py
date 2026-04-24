"""Tests for the baseline-delta changelog generator."""

from __future__ import annotations

from pathlib import Path
from typing import cast

import pytest

from benchmarks import baseline_delta
from benchmarks.models import BenchmarkResultRow


def _row(
    entry_id: str,
    *,
    pitch_mean: float = 120.0,
    pitch_median: float = 118.0,
    pitch_label: str = "androgynous",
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
            "result": {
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


def test_render_delta_returns_empty_shift_for_identical_bundles() -> None:
    rows = [_row("entry-1"), _row("entry-2")]

    output = baseline_delta.render_delta(
        rows, list(rows), from_name="a", to_name="b"
    )

    assert "Entries in common: 2" in output
    assert "_None._" in output  # classification flips section
    # Shift lines all show zero mean / median / max.
    assert "+0.00 | +0.00 | 0.00" in output


def test_render_delta_is_deterministic() -> None:
    from_rows = [_row("entry-1", pitch_mean=120.0)]
    to_rows = [_row("entry-1", pitch_mean=135.0)]

    first = baseline_delta.render_delta(
        from_rows, to_rows, from_name="v1", to_name="v2"
    )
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

    assert "`pitch.mean`" in output
    assert "+20.00" in output
    assert "androgynous | feminine" in output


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


def test_cli_writes_markdown_to_out_path(tmp_path: Path) -> None:
    out = tmp_path / "delta.md"

    exit_code = baseline_delta.main(
        ["public-seed-v14", "public-seed-v15", "--out", str(out)]
    )

    assert exit_code == 0
    markdown = out.read_text()
    assert markdown.startswith("# Baseline delta: `public-seed-v14` → `public-seed-v15`")
