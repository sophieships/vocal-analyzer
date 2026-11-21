"""Formant ceiling scorecard: window cutting, per-token Hillenbrand comparison, private skip."""

from pathlib import Path

import numpy as np
import parselmouth
import pytest

from benchmarks.ceiling_scorecard import cut_windows, private_section
from benchmarks.validation.hillenbrand_compare import compare_runs, read_tokens

RATE = 16_000
HEADER = (
    "token,group,vowel,f0_bin,ceiling_hz,heuristic_ceiling_hz,ceiling_search_ran,"
    "reduced_order_search_ran,f1_hz,f2_hz,f3_hz,f4_hz,f5_hz,b4_hz,saved_f4_error_hz,"
    "b4_gt_600_hz,f4_f3_gap_le_400_hz,f4_low,f5_matches,broad_pole_candidate,"
    "broad_pole_in_judge_window"
)


def _ramp(seconds: int) -> parselmouth.Sound:
    """Sample i holds the value i, so a window's first value is its start index."""
    return parselmouth.Sound(np.arange(seconds * RATE, dtype=float)[None, :], RATE)


def _span(window: parselmouth.Sound | None) -> tuple[int, int] | None:
    if window is None:
        return None
    values = window.values[0]
    return int(values[0]), values.size


def test_long_recording_windows_have_exact_sample_ranges() -> None:
    windows = cut_windows(_ramp(100))  # 1,600,000 samples

    assert {name: _span(w) for name, w in windows.items()} == {
        "full": (0, 1_600_000),
        "first_60_s": (0, 960_000),
        "first_90_s": (0, 1_440_000),
        "middle_third": (533_333, 533_334),
        "last_90_s": (160_000, 1_440_000),
        "first_half": (0, 800_000),
        "second_half": (800_000, 800_000),
    }


def test_recording_shorter_than_90_s_has_no_90_s_windows() -> None:
    windows = cut_windows(_ramp(75))  # 1,200,000 samples

    assert {name: _span(w) for name, w in windows.items()} == {
        "full": (0, 1_200_000),
        "first_60_s": (0, 960_000),
        "first_90_s": None,
        "middle_third": (400_000, 400_000),
        "last_90_s": None,
        "first_half": (0, 600_000),
        "second_half": (600_000, 600_000),
    }


def _write_run(path: Path, rows: list[str]) -> Path:
    path.write_text("\n".join([HEADER, *rows]) + "\n", encoding="utf-8")
    return path


def test_per_token_comparison_counts_better_worse_and_lost_tokens(tmp_path: Path) -> None:
    filler = "<180 Hz,5000.0,5000.0,True,False"
    baseline = read_tokens(
        _write_run(
            tmp_path / "baseline.csv",
            [
                f"m01ae,men,ae,{filler},710.0,1850.0,2700.0,3500.0,3700.0,400.0,-100.0,"
                "False,False,False,False,False,False",
                f"b01iy,children,iy,{filler},460.0,3100.0,3500.0,3700.0,4400.0,950.0,-700.0,"
                "True,False,True,True,True,True",
            ],
        )
    )
    candidate = read_tokens(
        _write_run(
            tmp_path / "candidate.csv",
            [
                f"m01ae,men,ae,{filler},705.0,1800.0,2750.0,,3700.0,,,"
                "False,False,False,False,False,False",
                f"b01iy,children,iy,{filler},430.0,3050.0,3610.0,4380.0,4400.0,300.0,-20.0,"
                "False,False,False,False,False,False",
            ],
        )
    )
    labels = {"m01ae": (700.0, 1800.0, 2600.0, 3600.0), "b01iy": (450.0, 3000.0, 3600.0, 4400.0)}

    result = compare_runs(candidate, baseline, labels, margin_hz=20.0)
    every = result["cohorts"]["all"]

    # Errors (Hz), baseline -> candidate. F1: 10 -> 5 and 10 -> -20, both inside the margin.
    assert (every["f1"]["better"], every["f1"]["worse"]) == (0, 0)
    assert every["f1"]["baseline"]["mae_hz"] == pytest.approx(10.0)
    assert every["f1"]["candidate"]["mae_hz"] == pytest.approx(12.5)
    # F2: 50 -> 0 and 100 -> 50.
    assert (every["f2"]["better"], every["f2"]["worse"]) == (2, 0)
    # F3: 100 -> 150 (worse) and -100 -> 10 (better).
    assert (every["f3"]["better"], every["f3"]["worse"]) == (1, 1)
    assert every["f3"]["candidate"]["mae_hz"] == pytest.approx(80.0)
    # F4: -100 -> missing, -700 -> -20. The F4 limit is 180 Hz at both labels.
    assert every["f4"] == {
        "labeled": 2,
        "candidate": {"compared": 1, "missing": 1, "mae_hz": 20.0, "within_tolerance": 1.0},
        "baseline": {"compared": 2, "missing": 0, "mae_hz": 400.0, "within_tolerance": 0.5},
        "better": 1,
        "worse": 0,
        "lost": 1,
        "gained": 0,
    }
    children = result["cohorts"]["children"]
    assert (children["tokens"], children["f3"]["better"], children["f3"]["worse"]) == (1, 1, 0)
    # The broad-pole set is the baseline's flags; the candidate cleared b01iy's flag.
    broad = result["cohorts"]["broad_pole_candidates"]
    assert (broad["tokens"], broad["f4"]["baseline"]["mae_hz"]) == (1, 700.0)


@pytest.mark.parametrize("directory", [None, Path("absent")])
def test_private_section_skips_without_a_directory(tmp_path: Path, directory) -> None:
    section = private_section(None if directory is None else tmp_path / directory)

    assert section["status"] == "skipped"
    assert section["reason"].startswith("Private recordings skipped: ")
    assert "rows" not in section
