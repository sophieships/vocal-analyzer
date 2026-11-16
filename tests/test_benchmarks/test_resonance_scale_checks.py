"""The manipulations and summaries of the resonance scale checks, on made-up inputs."""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import parselmouth
import pytest

from benchmarks.resonance_scale import checks
from benchmarks.resonance_scale.checks import (
    add_noise,
    contiguous_segments,
    high_band_db,
    raise_aperiodicity,
    recording_runs,
    warp_envelope,
)
from benchmarks.resonance_scale.checks_report import (
    curve_shape,
    local_minima,
    separation,
    slope,
    summarize,
)
from vocal_analyzer.engine.resonance_scale import MAX_HARMONICS, HarmonicFrames

RATE = 16000.0
FREQS = np.linspace(0.0, 8000.0, 801)  # 10 Hz per bin


def _peak_envelope(peak_hz: float) -> np.ndarray:
    return np.exp(-(((FREQS - peak_hz) / 100.0) ** 2))[None, :] + 1e-6


@pytest.mark.parametrize(("ratio", "moved_hz"), [(1.10, 1100.0), (0.90, 900.0), (1.00, 1000.0)])
def test_warping_moves_a_spectral_peak_to_ratio_times_its_frequency(ratio, moved_hz):
    warped = warp_envelope(_peak_envelope(1000.0), ratio)

    assert FREQS[np.argmax(warped[0])] == moved_hz


def test_warping_interpolates_in_log_power():
    # At a ratio of 2, output bin 1 reads halfway between input bins 0 and 1: the geometric
    # mean of 1 and 9 is 3; their arithmetic mean would be 5.
    warped = warp_envelope(np.array([[1.0, 9.0, 9.0, 9.0]]), 2.0)

    assert warped[0, 1] == pytest.approx(3.0)


def test_warping_below_one_holds_the_top_value_past_the_band():
    envelope = _peak_envelope(1000.0)
    envelope[0, -1] = 0.5

    warped = warp_envelope(envelope, 0.80)

    # 7,000 Hz reads the source at 8,750 Hz, past the top bin at 8,000 Hz.
    assert warped[0, 700] == pytest.approx(0.5)
    assert warped[0, -1] == pytest.approx(0.5)


def test_raised_aperiodicity_is_multiplied_by_the_gain_and_capped_at_one():
    raised = raise_aperiodicity(np.array([0.001, 0.05, 0.5]), 20.0)

    np.testing.assert_allclose(raised, [0.01, 0.5, 1.0])


def test_added_noise_sits_the_stated_snr_below_the_signal_power():
    signal = np.sin(2 * np.pi * 220.0 * np.arange(16000) / RATE)  # mean power 0.5

    noisy = add_noise(signal, 20.0, np.random.default_rng(0))

    assert np.mean((noisy - signal) ** 2) == pytest.approx(0.005)


def test_contiguous_segments_return_the_requested_frames_in_at_most_m_runs():
    index = contiguous_segments(1000, 4, 301, np.random.default_rng(3))

    assert len(index) == 301
    assert len(np.unique(index)) == 301
    assert index.min() >= 0 and index.max() < 1000
    assert (np.diff(index) > 1).sum() <= 3


def test_high_band_level_is_the_high_mean_minus_the_mid_mean():
    f0 = np.array([200.0, 200.0, 200.0])
    fk = 200.0 * np.arange(1, MAX_HARMONICS + 1)
    mask = np.tile((fk >= 150.0) & (fk <= 5500.0), (3, 1))
    level = np.zeros((3, MAX_HARMONICS), dtype=np.float32)
    level[:, (fk >= 1000.0) & (fk <= 3400.0)] = -10.0
    level[:, fk >= 3600.0] = [[-40.0], [-30.0], [-35.0]]

    assert high_band_db(HarmonicFrames(f0, level, mask)) == pytest.approx(-25.0)


def test_separation_finds_a_zero_error_threshold_when_the_groups_do_not_overlap():
    assert separation([-20.0, -18.0], [-40.0, -35.0]) == (-27.5, 0)


def test_separation_counts_the_errors_of_the_best_threshold_when_they_overlap():
    _threshold, errors = separation([-20.0, -38.0], [-40.0, -35.0])

    assert errors == 1


def _curve(margin: float) -> list[float]:
    """49 shifts at a cost of 10 with the best, 0, at index 24 and, for a margin under 1, a
    second minimum 16 bins away at 10 times the margin."""
    curve = [10.0] * 49
    curve[24] = 0.0
    if margin < 1.0:
        curve[40] = 10.0 * margin
    return curve


def _reading(scale: float, margin: float = 1.0) -> dict:
    return {"scale": scale, "low": scale * 0.99, "high": scale * 1.01, "cost_curve": _curve(margin)}


def _formant_results(exponent: float) -> dict[str, dict]:
    ratios = (0.80, 0.90, 1.00, 1.10, 1.20)
    return {
        speaker: {"original": _reading(base)}
        | {f"formant:{r:.2f}": _reading(base * r**exponent) for r in ratios}
        for speaker, base in (("a", 0.9), ("b", 1.1))
    }


@pytest.mark.parametrize(("exponent", "slope"), [(1.0, 1.0), (0.5, 0.5)])
def test_formant_summary_slope_follows_the_readings(exponent, slope):
    tables = summarize(_formant_results(exponent), ["formant"])["formant"]["tables"]

    (row,) = tables[1]["rows"]
    assert row[0] == 2
    assert row[1:] == pytest.approx([slope, slope, slope])


def test_slope_is_fitted_with_an_intercept():
    # y = 1 + 2x; a line forced through zero would have a slope of 13 / 5 = 2.6.
    assert slope([0.0, 1.0, 2.0], [1.0, 3.0, 5.0]) == pytest.approx(2.0)


def test_formant_summary_counts_intervals_that_cover_the_true_ratio():
    rows = summarize(_formant_results(0.5), ["formant"])["formant"]["tables"][0]["rows"]
    by_ratio = {row[0]: row for row in rows}

    # At half the log change a ratio of 1.10 reads 1.0488; the intervals allow up to
    # 1.0488 · 1.01 / 0.99 = 1.0700, which misses 1.10. A ratio of 0.90 reads 0.9487, down to
    # 0.9487 · 0.99 / 1.01 = 0.9299, which misses 0.90.
    assert by_ratio["1.10"][-1] == 0
    assert by_ratio["0.90"][-1] == 0
    assert by_ratio["1.10"][1] == pytest.approx(100 * math.log(1.10))
    assert by_ratio["1.10"][3] == pytest.approx(50 * math.log(1.10))
    assert summarize(_formant_results(1.0), ["formant"])["formant"]["tables"][0]["rows"][1][-1] == 2


def test_local_minima_count_an_end_point_lower_than_its_one_neighbour():
    # Index 0 is under its neighbour 3, index 2 under 3 and 4, index 5 under 4; the run of
    # two 4s is no minimum.
    assert local_minima([1.0, 3.0, 2.0, 4.0, 4.0, 0.0]) == [0, 2, 5]


def test_a_run_of_equal_costs_under_both_sides_is_one_minimum_at_its_first_index():
    assert local_minima([5.0, 2.0, 2.0, 2.0, 6.0, 1.0, 7.0]) == [1, 5]
    assert local_minima([3.0, 3.0, 3.0]) == [0]


def test_a_curve_with_one_minimum_has_no_competitor_and_a_margin_of_one():
    assert curve_shape([5.0, 3.0, 1.0, 3.0, 5.0]) == {
        "margin": 1.0,
        "depth": 4.0,
        "competitor_scale": None,
    }


def test_a_second_minimum_seven_bins_away_is_no_competitor():
    curve = [10.0] * 49
    curve[10], curve[17] = 0.0, 1.0

    assert curve_shape(curve)["margin"] == 1.0


def test_a_second_minimum_eight_bins_away_competes():
    curve = [10.0] * 49
    curve[10], curve[18] = 0.0, 1.0

    assert curve_shape(curve)["margin"] == 0.1


def test_a_distant_run_of_costs_equal_to_the_best_has_a_margin_of_zero():
    curve = [10.0] * 49
    curve[10], curve[30], curve[31] = 0.0, 0.0, 0.0

    assert curve_shape(curve)["margin"] == 0.0


def test_the_margin_keeps_its_full_precision():
    # 2.9996 of a depth of 10 is under a threshold of 0.3; rounded to four places it is not.
    curve = [10.0] * 49
    curve[10], curve[30] = 0.0, 2.9996

    assert curve_shape(curve)["margin"] < 0.3


def test_an_end_point_minimum_competes():
    # Index 0 is a shift of -24 bins, a scale of 2^(-24/48) = 0.7071; its cost of 2 sits 2/10
    # of the depth above the best.
    curve = [10.0] * 49
    curve[0], curve[24] = 2.0, 0.0

    assert curve_shape(curve) == {"margin": 0.2, "depth": 10.0, "competitor_scale": 0.7071}


def test_the_lowest_of_several_distant_minima_competes():
    # Index 40 is a shift of 16 bins, a scale of 2^(16/48) = 1.2599.
    curve = [10.0] * 49
    curve[5], curve[24], curve[40] = 6.0, 0.0, 3.0

    assert curve_shape(curve) == {"margin": 0.3, "depth": 10.0, "competitor_scale": 1.2599}


def test_two_equal_minima_have_a_margin_of_zero():
    # The arg-min is the first, index 10; the other, index 30, is a shift of 6 bins, a scale
    # of 2^(6/48) = 1.0905.
    curve = [10.0] * 49
    curve[10], curve[30] = 0.0, 0.0

    assert curve_shape(curve) == {"margin": 0.0, "depth": 10.0, "competitor_scale": 1.0905}


# Per speaker and ratio: the reading's error from the true change, and its curve's margin.
# a 0.90 is wrong at margin 0.15, a 1.10 good at 0.05, a 1.20 wrong with no competitor;
# b 0.90 is good at 0.45, b 1.10 neither (error 3) at 0.25, b 1.20 good with no competitor.
READINGS = {
    "a": {"0.90": (10.0, 0.15), "1.10": (1.0, 0.05), "1.20": (-6.0, 1.0)},
    "b": {"0.90": (0.0, 0.45), "1.10": (3.0, 0.25), "1.20": (0.0, 1.0)},
}
ORIGINAL_MARGINS = {"a": 0.35, "b": 1.0}


def _competitor_tables(
    all_readings: dict = READINGS, originals: dict = ORIGINAL_MARGINS, baseline: float = 1.0
) -> list[dict]:
    """``baseline`` is the margin of every speaker's 1.00 resynthesis."""
    results = {}
    for speaker, readings in all_readings.items():
        record = {"original": _reading(1.0, originals[speaker])}
        record["formant:1.00"] = _reading(1.0, baseline)
        for ratio, (error, margin) in readings.items():
            record[f"formant:{ratio}"] = _reading(float(ratio) * math.exp(error / 100), margin)
        results[speaker] = record
    return summarize(results, ["formant"])["formant"]["tables"][2:]


def test_competitor_counts_per_ratio():
    rows = _competitor_tables()[0]["rows"]

    assert rows == [
        ["original", 2, 1, 10.0],
        ["1.00", 2, 0, 10.0],
        ["0.90", 2, 2, 10.0],
        ["1.10", 2, 2, 10.0],
        ["1.20", 2, 0, 10.0],
    ]


def test_withholding_by_margin_counts_wrong_removed_good_lost_and_originals():
    rows = _competitor_tables()[1]["rows"]

    # Threshold, withheld, wrong removed, good lost, wrong left, originals withheld, slopes.
    assert [row[:7] for row in rows] == [
        ["none", 0, 0, 0, 2, 0, 2],
        [0.1, 1, 0, 1, 2, 0, 2],
        [0.2, 2, 1, 1, 1, 0, 1],
        [0.3, 3, 1, 1, 1, 0, 1],
        [0.4, 3, 1, 1, 1, 1, 1],
        [0.5, 4, 1, 2, 1, 1, 0],
    ]


def test_withholding_by_margin_refits_the_slopes_on_the_kept_readings():
    rows = _competitor_tables()[1]["rows"]

    # At 0.3 only b keeps three points, the baseline and its exact 0.90 and 1.20 readings.
    assert rows[3][7:] == pytest.approx([1.0, 1.0, 0])
    assert rows[5][7:] == [None, None, 0]


def test_wrong_starts_above_five_and_good_ends_at_two_and_a_half():
    # Every reading has a margin of 0.05, so the 0.1 threshold withholds all four. Errors of
    # 5.1 and -5.1 are wrong, 4.9 is neither, 2.4 and -2.4 are good, 2.6 is neither.
    readings = {
        "a": {"0.90": (5.1, 0.05), "1.10": (4.9, 0.05), "1.20": (-5.1, 0.05)},
        "b": {"0.90": (2.4, 0.05), "1.10": (2.6, 0.05), "1.20": (-2.4, 0.05)},
    }

    rows = _competitor_tables(readings, {"a": 1.0, "b": 1.0})[1]["rows"]

    # Threshold, withheld, wrong removed, good lost, wrong left.
    assert rows[0][:5] == ["none", 0, 0, 0, 2]
    assert rows[1][:5] == [0.1, 6, 2, 2, 0]


def test_a_baseline_with_a_close_competitor_stays_the_reference():
    # The original and the 1.00 resynthesis both have a margin of 0.05; the changed readings
    # are exact and have no competitor. No reading is withheld, each speaker keeps a slope of
    # 1 through the baseline, and both originals count as withheld from 0.1 up.
    readings = {
        "a": {"0.90": (0.0, 1.0), "1.10": (0.0, 1.0)},
        "b": {"0.90": (0.0, 1.0), "1.10": (0.0, 1.0)},
    }

    rows = _competitor_tables(readings, {"a": 0.05, "b": 0.05}, baseline=0.05)[1]["rows"]

    assert rows[0][:7] == ["none", 0, 0, 0, 0, 0, 2]
    assert rows[1][:7] == [0.1, 0, 0, 0, 0, 2, 2]
    assert rows[1][7:9] == pytest.approx([1.0, 1.0])


def _touch(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")
    return path


def test_recordings_are_found_in_folders_and_named_after_their_parent(tmp_path):
    take = _touch(tmp_path / "a" / "x" / "take.wav")
    other = _touch(tmp_path / "b" / "y" / "other.wav")
    second = _touch(tmp_path / "b" / "y" / "take.wav")
    _touch(tmp_path / "b" / "y" / "notes.txt")
    solo = _touch(tmp_path / "c" / "z" / "solo.wav")

    runs = recording_runs([tmp_path / "a", tmp_path / "b", solo, take])

    assert runs == [
        ("x", str(take.resolve())),
        ("y/other", str(other.resolve())),
        ("y/take", str(second.resolve())),
        ("z", str(solo.resolve())),
    ]


def test_recordings_whose_parent_and_stem_both_match_are_refused(tmp_path):
    _touch(tmp_path / "a" / "x" / "take.wav")
    _touch(tmp_path / "b" / "x" / "take.wav")

    with pytest.raises(ValueError, match="x/take"):
        recording_runs([tmp_path])


def test_a_missing_recordings_path_is_refused(tmp_path):
    with pytest.raises(ValueError, match="neither a file nor a directory"):
        recording_runs([tmp_path / "absent.wav"])


def _harmonic_wav(path: Path, f0_hz: float) -> None:
    rate = 16000
    t = np.arange(4 * rate) / rate
    phase = 2 * np.pi * np.cumsum(f0_hz * (1 + 0.03 * np.sin(2 * np.pi * 3 * t))) / rate
    samples = sum(np.sin(k * phase) / k for k in range(1, 40))
    path.parent.mkdir(parents=True, exist_ok=True)
    parselmouth.Sound(0.1 * samples / np.abs(samples).max(), rate).save(str(path), "WAV")


def test_a_recordings_run_measures_each_file_and_caches_same_stems_apart(tmp_path, monkeypatch):
    _harmonic_wav(tmp_path / "in" / "a" / "x" / "take.wav", 150.0)
    _harmonic_wav(tmp_path / "in" / "b" / "y" / "take.wav", 200.0)
    monkeypatch.setattr(checks, "CHECKS_DIR", tmp_path / "cache")
    out = tmp_path / "out"

    recordings = ["--recordings", str(tmp_path / "in"), "--checks", "noise"]
    checks.main([*recordings, "--output-dir", str(out), "--workers", "1"])

    speakers = json.loads((out / "checks.json").read_text())["speakers"]
    assert sorted(speakers) == ["x", "y"]
    # Four conditions (original and three noise levels) for each of the two files.
    assert len(list((tmp_path / "cache").rglob("*.json"))) == 8
    # A steady synthetic tone gives no scale, but its curve over the 49 shifts is kept.
    assert all(len(r["cost_curve"]) == 49 for s in speakers.values() for r in s.values())
    assert (out / "checks.md").read_text().startswith("2 recordings, each file whole.")


def test_two_names_that_differ_only_in_a_slash_are_cached_apart(tmp_path):
    _harmonic_wav(tmp_path / "take.wav", 150.0)
    cache = tmp_path / "cache"

    for name in ("x/a", "x_a"):
        checks.speaker_job((name, str(tmp_path / "take.wav"), ("original",), str(cache)))

    assert len(list(cache.glob("*.json"))) == 2


def test_a_recordings_run_needs_an_output_directory(tmp_path):
    with pytest.raises(SystemExit):
        checks.main(["--recordings", str(tmp_path), "--checks", "noise"])
