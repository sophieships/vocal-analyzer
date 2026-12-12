"""Synthetic contact waveforms and matched voice-quality contrasts."""

from dataclasses import replace

import numpy as np
import pytest

from benchmarks.validation.egg_contact import contact_track
from benchmarks.validation.vocal_weight import (
    A3,
    BALANCE,
    _synthetic_table,
    _tracking,
    add_composites,
    band,
    concordance,
    level_fit,
    matched_pairs,
)
from benchmarks.validation.vocal_weight_measure import Unit


@pytest.mark.parametrize("sign", [-1, 1])
def test_hybrid_contact_quotient_uses_falling_three_sevenths_crossing(sign):
    phase = np.arange(20000) * 220 / 20000 % 1
    # Raised cosine closes fastest at .06 and crosses 3/7 on the fall at .403727.
    rise = (1 - np.cos(np.pi * phase / 0.12)) / 2
    fall = (1 + np.cos(np.pi * (phase - 0.12) / 0.52)) / 2
    pulse = np.where(phase < 0.12, rise, np.where(phase < 0.64, fall, 0))
    track = contact_track(sign * pulse, 20000)
    assert track is not None
    assert len(track.times) > 80
    np.testing.assert_allclose(track.cq, 0.343727, atol=0.006)
    assert np.median(track.f0) == pytest.approx(220, abs=0.5)


def test_symmetric_egg_has_no_reliable_polarity():
    wave = np.sin(np.arange(20000) * 2 * np.pi * 200 / 20000)
    assert contact_track(wave, 20000) is None


def _row(item, level, value, cq=0.5):
    return Unit("one", item, "i", 220, level, cq, {A3: value}, 0.0)


def test_level_fit_removes_between_speaker_and_vowel_offsets():
    rows = [_row("a", -21, 7), _row("b", -20, 6), _row("c", -19, 11)]
    offset = [replace(r, level=r.level + 10, values={A3: r.values[A3] - 40}) for r in rows]
    slope, scale = level_fit(
        [
            *rows,
            *(replace(r, speaker="two") for r in offset),
            *(replace(r, vowel="u") for r in offset),
        ],
        A3,
    )
    assert slope == pytest.approx(2)
    assert scale == pytest.approx(1.41421356)


def test_balance_applies_only_the_other_speakers_level_slope():
    rows = []
    for speaker, slope in (("one", 2), ("two", 5)):
        for level, noise in ((-1, 1), (0, -2), (1, 1)):
            x = slope * level + noise
            values = dict(zip((*BALANCE, A3), (x, x, -x, -x), strict=True))
            rows.append(Unit(speaker, "a", "i", 200, level, 0.5, values))
    add_composites(rows)
    # The first speaker changes by 4 across two dB. The held-out fit removes 10.
    assert rows[2].values["Balance"] - rows[0].values["Balance"] == pytest.approx(-4.24264069)
    assert rows[5].values["Balance+A3"] - rows[3].values["Balance+A3"] == pytest.approx(4.24264069)


def test_matching_respects_speaker_vowel_pitch_level_recording_and_band():
    a = _row("a", -20, 1)
    b = _row("b", -19, 2)
    assert [band(x) for x in (159.9, 160, 219.9, 220)] == [
        "<160",
        "160 to <220",
        "160 to <220",
        "≥220",
    ]
    for bad in (
        replace(b, speaker="two"),
        replace(b, vowel="u"),
        replace(b, f0=219),
        replace(b, f0=230),
        replace(b, level=-18.99),
        replace(b, item="a"),
    ):
        assert not matched_pairs([a, bad], same_item=False)
    assert matched_pairs([a, b, replace(b, item="c", level=-20.1)], same_item=False) == [
        (a, replace(b, item="c", level=-20.1))
    ]


def test_concordance_weights_speakers_equally_and_splits_ties():
    a, b = _row("a", -20, 3, 0.35), _row("b", -20, 1, 0.55)
    pairs = [
        (a, b),
        (a, replace(b, values={A3: 3})),
        (replace(a, speaker="two"), replace(b, speaker="two", values={A3: 4})),
    ]
    assert concordance(pairs, A3, -1) == "0.375 (3/2)"


def test_tracking_ranks_within_speaker_and_excludes_constant_series():
    rows = [_row(str(i), -20, 10 - i, i / 10) for i in range(1, 6)]
    rows.extend(replace(r, speaker="two", cq=0.9) for r in rows.copy())
    assert _tracking(rows, A3, -1) == "1.000 (5/1)"


def test_synthetic_table_reports_signed_normal_minus_breathy_and_missing_cells():
    rows = [
        Unit("synthetic", label, "a", 160, -20, None, {A3: value})
        for label, value in [("normal", 5), ("breathy", 9)]
    ]
    table = _synthetic_table(rows)
    assert "| breathy | `-(H1*-A3*)` | — | +4.00 (1) | — |" in table
    assert "| breathy | Alpha | — | — | — |" in table
