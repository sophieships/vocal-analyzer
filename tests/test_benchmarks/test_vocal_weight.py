"""Synthetic contact waveforms and matched voice-quality contrasts."""

from dataclasses import replace

import numpy as np
import parselmouth
import pytest

from benchmarks.validation import vocal_weight_inputs, vocal_weight_measure
from benchmarks.validation.egg_contact import contact_track, noise_floor, validity_mask
from benchmarks.validation.vocal_weight import (
    A3,
    BALANCE,
    CORRECTED,
    RAW,
    _concordance_interval,
    _interval,
    _synthetic_table,
    _tracking,
    _vowel_table,
    add_composites,
    band,
    concordance,
    level_fit,
    matched_pairs,
)
from benchmarks.validation.vocal_weight_inputs import Recording
from benchmarks.validation.vocal_weight_measure import Unit, _recording_rows, _unit


def _pulse(rate, f0):
    phase = np.arange(rate) * f0 / rate % 1
    # Raised cosine closes fastest at .06 and crosses 3/7 on the fall at .403727.
    rise = (1 - np.cos(np.pi * phase / 0.12)) / 2
    fall = (1 + np.cos(np.pi * (phase - 0.12) / 0.52)) / 2
    return np.where(phase < 0.12, rise, np.where(phase < 0.64, fall, 0))


@pytest.mark.parametrize("corpus,sign", [("svd", 1), ("ptdb", 1), ("arctic", -1)])
def test_recording_rows_align_nonoverlapping_excerpts_to_delayed_microphone(corpus, sign):
    # EGG closures at sample 5 of each cycle, microphone impulses 1 ms later.
    mic = np.zeros(16000)
    mic[21::80] = 1
    record = Recording(
        f"{corpus}:one", "a", "i" if corpus == "svd" else "", mic, sign * _pulse(16000, 200), 16000
    )
    rows = _recording_rows(record)
    if corpus == "svd":
        whole = rows.pop(0)
        assert whole.start is None
        assert whole.cq == pytest.approx(0.343727, abs=0.001)
    assert [r.start for r in rows] == pytest.approx([0.031, 0.191, 0.351, 0.511, 0.671])
    for row in rows:
        assert row.cq == pytest.approx(0.343727, abs=0.001)
        assert row.f0 == pytest.approx(200, abs=0.1)
        assert row.level == pytest.approx(-19.0309, abs=0.001)


def test_symmetric_egg_uses_corpus_polarity():
    wave = np.sin(np.arange(20000) * 2 * np.pi * 250 / 20000)
    track = contact_track(wave, 20000, polarity=1)
    assert track is not None
    assert np.median(track.f0) == pytest.approx(250, abs=0.5)
    assert np.median(track.cq) == pytest.approx(0.5228, abs=0.001)


def test_noise_floor_uses_unvoiced_ranges_and_caps_at_tenth_of_voiced_median():
    blocks = np.array([[0, 1], [0, 2], [0, 40], [0, 60]])
    voiced = np.array([False, False, True, True])
    assert noise_floor(blocks, voiced) == pytest.approx(2.4)
    blocks[2:] //= 5
    assert noise_floor(blocks, voiced) == pytest.approx(1.0)


def test_cycle_requires_amplitude_above_floor_and_praat_within_fifty_cents():
    periods = np.full(5, 0.005)
    praat = np.array([200, 200, 205.85, 205.87, 0])
    cq = np.full(5, 0.4)
    valid = validity_mask(periods, praat, np.array([1, 1.01, 2, 2, 2]), 1, cq, cq)
    assert valid.tolist() == [False, True, True, False, False]


def test_pressure_normalization_preserves_original_level(monkeypatch):
    def check_pressure(sound):
        assert sound.duration == pytest.approx(0.16)
        assert np.sqrt(np.mean(sound.values**2)) == pytest.approx(0.05)
        return {}, None

    monkeypatch.setattr(vocal_weight_measure, "measure_pressure", check_pressure)
    sound = parselmouth.Sound(np.tile([0.25, -0.25], 1280), 16000)
    row = _unit(sound, "one", "a", "i", 220, 0.5)
    assert row.level == pytest.approx(-12.0412, abs=0.0001)


def test_failed_ptdb_speaker_digest_leaves_cache_empty(tmp_path, monkeypatch):
    monkeypatch.setattr(vocal_weight_inputs, "CORPUS_DIR", tmp_path)
    monkeypatch.setattr(vocal_weight_inputs.ptdb_tug, "_fetch_bytes", lambda url: (b"bad", 0, ""))
    with pytest.raises(ValueError, match="digest mismatch"):
        list(vocal_weight_inputs._ptdb("F01", ["001"], "0" * 64))
    assert not any(path.is_file() for path in tmp_path.rglob("*"))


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


def test_tracking_averages_vowel_correlations_before_taking_speaker_median():
    rows = [_row(str(i), -20, 10 - i, i / 10) for i in range(1, 6)]
    rows += [replace(r, speaker="two") for r in rows]
    rows += [replace(_row(str(i), -20, i, i / 10), vowel="u") for i in range(1, 9)]
    assert _tracking(rows, A3, -1) == "0.500 (18/2)"


def test_vowel_table_reports_negated_harmonics_and_paired_difference():
    rows = [
        Unit(speaker, str(i), "i", 220, -20, i / 10, {RAW: -i, CORRECTED: c})
        for speaker, corrected in (("one", (1, 2, 3)), ("two", (1, 3, 2)))
        for i, c in enumerate(corrected, 1)
    ]
    rows.extend([replace(rows[0], f0=300), replace(rows[1], values={RAW: 4})])
    assert (
        "| i | 6 | 2 | 1.000 | 1.000 to 1.000 | -0.750 | -1.000 to -0.500 | "
        "1.750 | 1.500 to 2.000 |"
    ) in _vowel_table(rows)


def test_interval_uses_central_95_percent_of_draws():
    assert _interval(np.arange(41)) == "1.000 to 39.000"


def test_concordance_bootstrap_resamples_speakers_not_pairs():
    pairs = []
    for i in range(6):
        a = replace(_row("a", -20, 1, 0.4), speaker=str(i))
        b = replace(_row("b", -20, 0 if i == 0 else 2, 0.6), speaker=str(i))
        pairs.extend([(a, b)] * (40 if i == 0 else 1))
    assert _concordance_interval(pairs[:40], A3) == "—"
    assert _concordance_interval(pairs, A3) == "0.500 to 1.000"


def test_synthetic_table_orients_both_harmonic_differences_toward_lower_values():
    rows = [
        Unit("synthetic", "normal", "i", 220, -20, None, {RAW: 1, CORRECTED: 3}),
        Unit("synthetic", "breathy", "i", 220, -20, None, {RAW: 8, CORRECTED: 2}),
    ]
    table = _synthetic_table(rows)
    assert "| breathy | `-(H1-H2)` | — | — | +7.00 (1) |" in table
    assert "| breathy | `-(H1*-H2*)` | — | — | -1.00 (1) |" in table
