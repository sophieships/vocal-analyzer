"""The F1-F3 series and summary of a saved take's stored formant tracks."""

from __future__ import annotations

import math

import pytest

from vocal_analyzer.engine.formants import _compute_formant_dispersion_hz
from vocal_analyzer.summaries.timeline_resonance import f1_f3_resonance


def _tracks(rows: list[tuple[float | None, float | None, float | None]], step: float) -> dict:
    return {"formant_tracks": [[i * step, f1, f2, f3] for i, (f1, f2, f3) in enumerate(rows)]}


def test_summary_is_the_median_of_row_spacings_not_the_spacing_of_medians():
    # Row values 900, 1200, 1000, 1200, 800: their median is 1000 Hz. The medians of F1 (500)
    # and F3 (2700) would give (2700 - 500) / 2 = 1100 Hz.
    timeline = _tracks(
        [
            (300, 1500, 2100),
            (500, 1500, 2900),
            (700, 1500, 2700),
            (400, 1500, 2800),
            (600, 1500, 2200),
        ],
        step=0.2,
    )

    resonance = f1_f3_resonance(timeline)

    assert resonance.summary.value_hz == 1000
    assert resonance.summary.support_s == 1.0
    assert resonance.summary.unavailable_reason is None
    assert resonance.summary.estimator == "timeline_burg_f1_f3_median_v1"
    assert resonance.row_estimator == "timeline_burg_f1_f3_v1"


def test_an_even_count_takes_the_mean_of_the_two_middle_values():
    # Row values 800, 900, 1100, 1300.
    timeline = _tracks(
        [(400, 1500, 2000), (500, 1500, 2300), (300, 1500, 2500), (200, 1500, 2800)], step=0.2
    )

    assert f1_f3_resonance(timeline).summary.value_hz == 1000


def test_unordered_missing_and_non_finite_rows_have_no_value():
    timeline = {
        "formant_tracks": [
            [0.0, 500, 1500, 2500],
            [0.1, 1500, 500, 2500],
            [0.2, 500, 2500, 1500],
            [0.3, 500, 500, 2500],
            [0.4, 0, 1500, 2500],
            [0.5, None, 1500, 2500],
            [0.6, math.nan, 1500, 2500],
            [0.7, 500, 1500, math.inf],
        ]
    }

    resonance = f1_f3_resonance(timeline)

    assert resonance.series == [
        (0.0, 1000.0),
        (0.1, None),
        (0.2, None),
        (0.3, None),
        (0.4, None),
        (0.5, None),
        (0.6, None),
        (0.7, None),
    ]
    assert resonance.summary.support_s == 0.1
    assert resonance.summary.value_hz is None
    assert resonance.summary.unavailable_reason == "short_support"


def test_the_row_rule_needs_three_ordered_formants():
    timeline = {
        "formant_tracks": [[0, 500, 1500, 2500], [1, 600, 1600, None], [2, None, None, None]]
    }

    assert f1_f3_resonance(timeline).series == [(0, 1000.0), (1, None), (2, None)]


def test_an_f4_moves_the_whole_recording_slope_and_not_the_f1_f3_spacing():
    formants = [(400, 2000, 2800, None), (400, 2000, 2800, 3300), (400, 2000, None, None)]
    offline = [_compute_formant_dispersion_hz(f1=a, f2=b, f3=c, f4=d) for a, b, c, d in formants]
    tracks = [[i, *row[:3]] for i, row in enumerate(formants)]

    contour = f1_f3_resonance({"formant_tracks": tracks}).series

    assert offline == [1200, 950, None]
    assert [value for _, value in contour] == [1200, 1200, None]


def _rounded_grid(usable: int) -> dict:
    """A 6.25 ms frame grid stored at 0.1 ms, as engine/timeline.py rounds it: consecutive
    times differ by 6.2 or 6.3 ms. Ten unvoiced rows precede the usable ones."""
    rows = [None] * 10 + [(500.0, 1500.0, 2500.0)] * usable
    return {
        "formant_tracks": [
            [round(0.0275 + i * 0.00625, 4), *(row or (None, None, None))]
            for i, row in enumerate(rows)
        ]
    }


@pytest.mark.parametrize(
    ("usable", "support_s", "value_hz", "reason"),
    [(79, 0.494, None, "short_support"), (80, 0.5, 1000.0, None)],
)
def test_support_counts_usable_rows_on_the_recovered_frame_step(
    usable, support_s, value_hz, reason
):
    summary = f1_f3_resonance(_rounded_grid(usable)).summary

    assert summary.support_s == support_s
    assert summary.value_hz == value_hz
    assert summary.unavailable_reason == reason


def test_support_counts_the_frames_missing_from_a_gap_in_the_times():
    """Times 0, 0.1, 0.2, 0.5, 0.6, 0.7 s with no formants at 0.2 s: the 0.3 s gap counts as
    three 0.1 s frames, so the step is 0.7 / 7 = 0.1 s and the five usable rows give 0.5 s.
    Dividing the span by the five observed intervals would give a 0.14 s step and 0.7 s."""
    row = (500.0, 1500.0, 2500.0)
    tracks = [
        [t, *(values or (None, None, None))]
        for t, values in [(0.0, row), (0.1, row), (0.2, None), (0.5, row), (0.6, row), (0.7, row)]
    ]

    summary = f1_f3_resonance({"formant_tracks": tracks}).summary

    assert summary.support_s == 0.5
    assert summary.value_hz == 1000.0
    assert summary.unavailable_reason is None


@pytest.mark.parametrize(
    "timeline",
    [None, {}, {"formant_tracks": None}, {"formant_tracks": []}],
)
def test_a_timeline_without_tracks_reads_unavailable(timeline):
    resonance = f1_f3_resonance(timeline)

    assert resonance.series == []
    assert resonance.summary.value_hz is None
    assert resonance.summary.support_s == 0.0
    assert resonance.summary.unavailable_reason == "no_tracks"


@pytest.mark.parametrize(
    "tracks",
    [
        "rows",
        [[0.0, 500, 1500]],
        [[0.0, 500, "1500", 2500]],
        [[True, 500, 1500, 2500]],
        [[0.2, 500, 1500, 2500], [0.1, 500, 1500, 2500]],
        [[0.1, 500, 1500, 2500], [0.1, 500, 1500, 2500]],
        [[None, 500, 1500, 2500]],
    ],
)
def test_malformed_tracks_read_unavailable(tracks):
    resonance = f1_f3_resonance({"formant_tracks": tracks})

    assert resonance.series == []
    assert resonance.summary.value_hz is None
    assert resonance.summary.unavailable_reason == "malformed_tracks"


def test_a_single_row_has_no_frame_step_and_no_support():
    summary = f1_f3_resonance({"formant_tracks": [[0.1, 500, 1500, 2500]]}).summary

    assert summary.support_s == 0.0
    assert summary.unavailable_reason == "short_support"
