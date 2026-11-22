"""Formant ceiling scorecard: window cutting, per-token Hillenbrand comparison, private skip."""

import io
import json
import sys
import wave
from itertools import cycle
from pathlib import Path

import numpy as np
import parselmouth
import pytest

from benchmarks import ceiling_scorecard
from benchmarks.ceiling_scorecard import (
    cut_windows,
    female_a_check,
    gap_summary,
    private_section,
    render_markdown,
    synthetic_section,
)
from benchmarks.validation import hillenbrand_compare
from benchmarks.validation.hillenbrand_compare import compare_runs, read_tokens
from vocal_analyzer.synthesis import SketchParams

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
        # Only b01iy has F4 in both runs, so the shared-token MAE is 700 -> 20.
        "matched": 1,
        "matched_mae_hz": {"baseline": 700.0, "candidate": 20.0},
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


def test_gained_tokens_and_unequal_token_sets(tmp_path: Path) -> None:
    filler = "<180 Hz,5000.0,5000.0,True,False"
    flags = "False,False,False,False,False,False"
    baseline = read_tokens(
        _write_run(
            tmp_path / "b.csv", [f"m01ae,men,ae,{filler},700.0,1800.0,2600.0,,3700.0,,,{flags}"]
        )
    )
    candidate = read_tokens(
        _write_run(
            tmp_path / "c.csv",
            [f"m01ae,men,ae,{filler},700.0,1800.0,2600.0,3650.0,3700.0,300.0,50.0,{flags}"],
        )
    )
    labels = {"m01ae": (700.0, 1800.0, 2600.0, 3600.0)}

    f4 = compare_runs(candidate, baseline, labels, margin_hz=20.0)["cohorts"]["all"]["f4"]

    assert (f4["gained"], f4["lost"], f4["matched"]) == (1, 0, 0)
    assert f4["matched_mae_hz"] == {"baseline": None, "candidate": None}
    extra = {**candidate, "w01ae": candidate["m01ae"]}
    with pytest.raises(ValueError, match="do not cover the same tokens"):
        compare_runs(extra, baseline, labels, margin_hz=20.0)

    # A shared token: F4 errors are 300 (baseline) and 10 (candidate). The candidate's
    # own-token MAE is (50 + 10) / 2 = 30, but the shared-token MAE uses w01iy only.
    shared = f"w01iy,women,iy,{filler},440.0,2800.0,3300.0"
    baseline = read_tokens(
        _write_run(
            tmp_path / "b2.csv",
            [
                f"m01ae,men,ae,{filler},700.0,1800.0,2600.0,,3700.0,,,{flags}",
                f"{shared},4600.0,4900.0,300.0,300.0,{flags}",
            ],
        )
    )
    candidate = read_tokens(
        _write_run(
            tmp_path / "c2.csv",
            [
                f"m01ae,men,ae,{filler},700.0,1800.0,2600.0,3650.0,3700.0,300.0,50.0,{flags}",
                f"{shared},4310.0,4900.0,300.0,10.0,{flags}",
            ],
        )
    )
    labels = {**labels, "w01iy": (440.0, 2800.0, 3300.0, 4300.0)}

    f4 = compare_runs(candidate, baseline, labels, margin_hz=20.0)["cohorts"]["all"]["f4"]

    assert f4["candidate"]["mae_hz"] == pytest.approx(30.0)
    assert (f4["gained"], f4["matched"]) == (1, 1)
    assert f4["matched_mae_hz"] == {"baseline": 300.0, "candidate": 10.0}


def test_gap_summary_lists_every_window_and_counts_short_recordings() -> None:
    def gaps(**windows: tuple[float | None, float]) -> dict:
        return {
            "gaps": {
                name: {"dispersion_hz": d, "ceiling_hz": c} for name, (d, c) in windows.items()
            }
        }

    long = gaps(
        first_60_s=(30.0, 250.0),
        first_90_s=(-10.0, 0.0),
        middle_third=(None, -500.0),
        last_90_s=(20.0, 0.0),
        first_half=(5.0, 0.0),
        second_half=(-40.0, 250.0),
    )
    short = gaps(middle_third=(50.0, 0.0), first_half=(-15.0, -250.0), second_half=(0.0, 0.0))

    summary = gap_summary([long, short])

    assert summary["first_60_s"] == {
        "too_short": 1,
        "dispersion_hz": {"n": 1, "missing": 0, "median_abs_hz": 30.0, "max_abs_hz": 30.0},
        "ceiling_hz": {"n": 1, "missing": 0, "median_abs_hz": 250.0, "max_abs_hz": 250.0},
    }
    assert summary["middle_third"]["dispersion_hz"] == {
        "n": 1,
        "missing": 1,
        "median_abs_hz": 50.0,
        "max_abs_hz": 50.0,
    }
    assert summary["middle_third"]["ceiling_hz"]["median_abs_hz"] == 250.0
    # Absolute dispersion gaps over all windows: 0, 5, 10, 15, 20, 30, 40, 50.
    assert summary["all windows"]["too_short"] == 3
    assert summary["all windows"]["dispersion_hz"] == {
        "n": 8,
        "missing": 1,
        "median_abs_hz": 17.5,
        "max_abs_hz": 50.0,
    }
    only_short = gap_summary([short])
    assert only_short["last_90_s"]["too_short"] == 1
    assert only_short["last_90_s"]["dispersion_hz"]["n"] == 0


@pytest.mark.parametrize(
    ("results", "passed", "detail"),
    [
        (
            [{"entry_id": "spaa-female-a", "result": {"formants": {"f4_median": 4311.0}}}],
            True,
            "F4 4311.0 Hz, off by +180.0 Hz",
        ),
        (
            [{"entry_id": "spaa-female-a", "result": {"formants": {"f4_median": 4312.0}}}],
            False,
            "F4 4312.0 Hz, off by +181.0 Hz",
        ),
        (
            [{"entry_id": "spaa-female-a", "result": {"formants": {"f4_median": 3951.0}}}],
            True,
            "F4 3951.0 Hz, off by -180.0 Hz",
        ),
        (
            [{"entry_id": "spaa-female-a", "result": {"formants": {"f4_median": 3950.0}}}],
            False,
            "F4 3950.0 Hz, off by -181.0 Hz",
        ),
        (
            [{"entry_id": "spaa-female-a", "result": {"formants": {"f4_median": None}}}],
            False,
            "F4 missing",
        ),
        ([], False, "F4 missing"),
    ],
)
def test_female_a_check_passes_within_180_hz_of_4131_hz(results, passed, detail) -> None:
    row = female_a_check(results)

    assert row == {
        "check": "spaa-female-a F4 within 180 Hz of 4131 Hz",
        "passed": passed,
        "detail": detail,
    }


@pytest.mark.parametrize("directory", [None, Path("absent"), Path("no-audio")])
def test_private_section_skips_without_audio(tmp_path: Path, directory) -> None:
    (tmp_path / "no-audio").mkdir()
    (tmp_path / "no-audio" / "notes.txt").write_text("not audio", encoding="utf-8")

    section = private_section(None if directory is None else tmp_path / directory)

    assert section["status"] == "skipped"
    assert section["reason"].startswith("Private recordings skipped: ")
    assert "rows" not in section


def test_recording_row_shows_the_largest_absolute_gap_and_its_window() -> None:
    record = {
        "recording": "clip-1",
        "duration_s": 20.0,
        "windows": {"full": {"ceiling_hz": 5000.0, "dispersion_hz": 1000.0}},
        "gaps": {
            "middle_third": {"dispersion_hz": None, "ceiling_hz": 0.0},
            "first_half": {"dispersion_hz": 30.0, "ceiling_hz": 250.0},
            "second_half": {"dispersion_hz": -40.0, "ceiling_hz": -500.0},
        },
    }
    skipped = {"status": "skipped", "reason": "skipped here"}
    card = {
        "synthetic": skipped,
        "librispeech": {"status": "measured", "rows": [record], "summary": gap_summary([record])},
        "private": skipped,
        "acceptance": skipped,
        "hillenbrand": skipped,
    }

    markdown = render_markdown(card)

    assert "| clip-1 | 20.0 | 5000.0 | 1000.0 | -40.0 (second_half) | -500.0 (second_half) |" in (
        markdown.splitlines()
    )


def _silent_wav() -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(16_000)
        writer.writeframes(bytes(3_200))
    return buffer.getvalue()


def test_synthetic_d4_error_uses_the_saved_dispersion(monkeypatch: pytest.MonkeyPatch) -> None:
    # Configured F1-F4 are 500, 1500, 2500 and 3500 Hz: a 1000 Hz dispersion.
    params = SketchParams(
        f0_hz=110.0,
        formants_hz=(500.0, 1500.0, 2500.0, 3500.0, 4500.0),
        bandwidths_hz=(80.0, 90.0, 120.0, 150.0, 200.0),
        oq=0.6,
        tilt_db=0.0,
        ah_db=-60.0,
        duration_s=4.0,
        vowel="a",
    )
    # The second analysis has all four medians but no saved dispersion (a discarded VTL).
    saved = cycle(
        [
            {
                "ceiling_hz": 5000.0,
                "dispersion_hz": 1100.0,
                "f1": 500.0,
                "f2": 1500.0,
                "f3": 2500.0,
                "f4": 3600.0,
            },
            {
                "ceiling_hz": 5000.0,
                "dispersion_hz": None,
                "f1": 500.0,
                "f2": 1500.0,
                "f3": 2500.0,
                "f4": 3400.0,
            },
        ]
    )
    monkeypatch.setattr("vocal_analyzer.synthesis.sketch_from_targets", lambda *a, **k: params)
    monkeypatch.setattr("vocal_analyzer.synthesis.render_sketch", lambda *a, **k: _silent_wav())
    monkeypatch.setattr(ceiling_scorecard, "measure", lambda sound: next(saved))

    summary = synthetic_section()["summary"]

    assert summary["d4_error_hz"] == {
        "n": 12,
        "missing": 12,
        "signed_median_hz": 100.0,
        "abs_median_hz": 100.0,
        "abs_p90_hz": 100.0,
    }
    assert summary["f4_error_hz"] == {
        "n": 24,
        "missing": 0,
        "signed_median_hz": 0.0,
        "abs_median_hz": 100.0,
        "abs_p90_hz": 100.0,
    }


def test_the_scorecard_run_writes_selected_sections_and_the_hillenbrand_table(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    filler = "<180 Hz,5000.0,5000.0,True,False"
    flags = "False,False,False,False,False,False"
    for name, f1 in (("baseline", 710.0), ("candidate", 760.0)):
        (tmp_path / name).mkdir()
        _write_run(
            tmp_path / name / "tokens.csv",
            [f"m01ae,men,ae,{filler},{f1},1800.0,2600.0,3600.0,3700.0,400.0,0.0,{flags}"],
        )
    monkeypatch.setattr(
        hillenbrand_compare,
        "steady_state_labels",
        lambda: {"m01ae": (700.0, 1800.0, 2600.0, 3600.0)},
    )
    output = tmp_path / "card"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "ceiling_scorecard",
            "--output",
            str(output),
            "--sections",
            "private",
            "--hillenbrand-candidate",
            str(tmp_path / "candidate"),
            "--hillenbrand-baseline",
            str(tmp_path / "baseline"),
        ],
    )

    ceiling_scorecard.main()

    card = json.loads((output / "scorecard.json").read_text())
    assert {name: section["status"] for name, section in card.items()} == {
        "synthetic": "skipped",
        "librispeech": "skipped",
        "private": "skipped",
        "acceptance": "skipped",
        "hillenbrand": "measured",
    }
    lines = (output / "scorecard.md").read_text().splitlines()
    assert "Section synthetic not selected." in lines
    assert "Private recordings skipped: no --private-dir given." in lines
    f1 = next(line for line in lines if line.startswith("| all (1) | F1 |"))
    assert f1.startswith("| all (1) | F1 | 1 | 10.0 | 60.0 | 1: 10.0 / 60.0 |")
    assert f1.endswith("| 0 | 1 | 0 | 0 |")
    f2 = next(line for line in lines if line.startswith("| all (1) | F2 |"))
    assert f2.endswith("| 100.0% / 100.0% | 0 | 0 | 0 | 0 |")


def test_the_scorecard_run_refuses_an_unknown_section(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        sys, "argv", ["ceiling_scorecard", "--output", str(tmp_path), "--sections", "synthetic,x"]
    )

    with pytest.raises(SystemExit) as refused:
        ceiling_scorecard.main()

    assert refused.value.code == 2
    assert not (tmp_path / "scorecard.json").exists()
