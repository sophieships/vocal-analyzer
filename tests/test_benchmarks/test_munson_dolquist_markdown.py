"""The Munson-Dolquist report rendered as Markdown."""

from __future__ import annotations

from benchmarks.validation.munson_dolquist_markdown import render_markdown


def _stats(n: int, median: float | None = None, p25: float = 0.0, p75: float = 0.0) -> dict:
    return {"n": n, "median": median, "p25": p25, "p75": p75}


REPORT = {
    "rows": {
        "analysed": 118,
        "stimuli": 120,
        "rated": 60,
        "speakers": 10,
        "rated_speakers": 5,
        "by_condition": {"b": 40, "y": 40, "f": 38},
    },
    "comparator": [
        {
            "metric": "pitch_median_hz",
            "workbook": "F0_mean",
            "unit": "Hz",
            "difference": _stats(58, -1.5, -3.0, 0.5),
            "workbook_available": _stats(60, 190.0),
            "ours_paired": _stats(58, 188.5),
            "workbook_paired": _stats(58, 190.2),
            "speakers_paired": 5,
            "spearman": 0.97,
        },
        {
            "metric": None,
            "workbook": "H1H2",
            "unit": "dB",
            "difference": _stats(0),
            "workbook_available": _stats(60, 4.2),
            "ours_paired": _stats(0),
            "workbook_paired": _stats(0),
            "speakers_paired": 0,
            "spearman": None,
        },
    ],
    "perturbation": [
        {
            "change": "y vs b",
            "nominal_ratio": 1.0,
            "pairs": 20,
            "speakers": 10,
            "ratios": {"pitch_median_hz": _stats(20, 1.01, 0.99, 1.03)},
        }
    ],
    "sibilant_band": {
        "rows_with_segments": 110,
        "speakers_with_segments": 10,
        "rows_matching_run_cog": 109,
        "workbook_m1_above_8k": 3,
        "source_rates_hz": {"44100": 110},
        "cog_16k_hz": _stats(110, 6100.0, 5800.0, 6400.0),
        "cog_native_hz": _stats(0),
    },
    "listener_association": [
        {
            "predictor": "pitch_median_hz",
            "group": "cis women",
            "answer": "man",
            "n": 60,
            "spearman": -0.62,
            "ci95": [-0.75, -0.45],
        }
    ],
}


def test_the_comparator_shows_paired_medians_or_the_workbook_median_alone() -> None:
    lines = render_markdown(REPORT).splitlines()

    assert lines[2] == (
        "118 of 120 stimuli analyzed, 60 rated, 10 speakers (5 in the rated subset). "
        "Conditions: b 40, y 40, f 38."
    )
    assert (
        "| `pitch_median_hz` | `F0_mean` | Hz | 60 | 58 | 5 | 188.5 | 190.2 | -1.5 [-3.0, 0.5] "
        "| 0.97 |"
    ) in lines
    assert "| No analyzer counterpart | `H1H2` | dB | 60 | 0 | 0 | - | 4.2 | - | - |" in lines


def test_perturbation_has_one_column_per_metric() -> None:
    lines = render_markdown(REPORT).splitlines()

    assert "| Contrast | Nominal ratio | Pairs | Speakers | `pitch_median_hz` |" in lines
    assert "| y vs b | 1.0 | 20 | 10 | 1.01 [0.99, 1.03] n=20 |" in lines


def test_the_sibilant_band_lists_each_measurement_but_not_the_source_rates() -> None:
    lines = render_markdown(REPORT).splitlines()

    assert "| `cog_16k_hz` | 110 | 6100.0 [5800.0, 6400.0] |" in lines
    assert "| `cog_native_hz` | 0 | - |" in lines
    assert not any("source_rates_hz" in line for line in lines)
    assert "| `pitch_median_hz` | cis women | man | 60 | -0.62 | [-0.75, -0.45] |" in lines


def test_a_report_without_the_sibilant_band_or_perturbations_leaves_those_rows_out() -> None:
    report = {**REPORT, "sibilant_band": None, "perturbation": []}

    lines = render_markdown(report).splitlines()

    assert "## /s/ band" not in lines
    assert "| Contrast | Nominal ratio | Pairs | Speakers |  |" in lines
