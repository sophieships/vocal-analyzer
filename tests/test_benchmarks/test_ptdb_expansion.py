from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from benchmarks import ptdb_expansion


def _row(
    speaker: str, ref: list[float], est: list[float], egg: list[float]
) -> ptdb_expansion.RowFrames:
    reference = np.zeros((len(ref), 4))
    reference[:, 0] = ref
    reference[:, 1] = [1.0 if value > 0 else 0.0 for value in ref]
    reference[:, 3] = 0.9
    return ptdb_expansion.RowFrames(
        entry_id=f"ptdb-tug-{speaker.lower()}-sa1",
        speaker_id=speaker,
        gold_standard=False,
        reference=reference,
        estimated_hz=np.asarray(est, dtype=float),
        egg_hz=np.asarray(egg, dtype=float),
    )


def test_screen_masks_only_frames_where_a_voiced_egg_disagrees_beyond_twenty_percent() -> None:
    row = _row(
        "F01",
        ref=[0.0, 200.0, 200.0, 200.0, 200.0, 200.0],
        est=[0.0, 200.0, 200.0, 100.0, 200.0, 200.0],
        egg=[150.0, 230.0, 250.0, 100.0, 0.0, np.nan],
    )

    # 230 Hz is 15 % off and kept; 250 Hz is 25 % off and 100 Hz 50 % off, both masked;
    # an unvoiced or ambiguous EGG frame cannot adjudicate and stays.
    assert row.masked.tolist() == [False, False, True, True, False, False]
    ref, est = row.frames(screened=True)
    assert ref.tolist() == [0.0, 200.0, 200.0, 200.0]
    assert est.tolist() == [0.0, 200.0, 200.0, 200.0]


def test_band_table_groups_frames_by_reference_f0() -> None:
    row = _row(
        "F01",
        ref=[170.0, 210.0, 260.0, 260.0, 320.0],
        est=[170.0, 0.0, 520.0, 262.0, 320.0],
        egg=[np.nan] * 5,
    )

    bands = {band["band_hz"]: band for band in ptdb_expansion.band_table([row], screened=False)}

    assert bands["<180"]["frames"] == 1
    assert bands["180-220"]["missing_rate"] == 1.0
    assert bands["220-250"] == {"band_hz": "220-250", "speakers": 0, "frames": 0}
    assert bands["250-300"]["frames"] == 2
    assert bands["250-300"]["gross_pitch_error_rate"] == 0.5
    assert bands["250-300"]["octave_error_rate"] == 0.5
    assert bands["250-300"]["fine_pitch_mae_hz"] == 2.0
    assert bands[">=300"]["gross_pitch_error_rate"] == 0.0


def test_derive_threshold_reads_the_coverage_quantile_for_each_bound() -> None:
    values = [float(n) for n in range(21)]

    assert ptdb_expansion.derive_threshold(values, "max") == pytest.approx(19.0)
    assert ptdb_expansion.derive_threshold(values, "min") == pytest.approx(1.0)


def test_speaker_bootstrap_interval_collapses_when_speakers_agree_and_widens_when_not() -> None:
    speakers = ["F01", "F01", "F02", "F02", "M01", "M01", "M02", "M02"]

    same = ptdb_expansion.speaker_bootstrap(speakers, [0.1] * 8, np.mean, iterations=200)
    spread = ptdb_expansion.speaker_bootstrap(
        speakers, [0.0, 0.0, 1.0, 1.0, 0.0, 0.0, 1.0, 1.0], np.mean, iterations=200
    )

    assert same == pytest.approx((0.1, 0.1))
    assert spread[0] < 0.5 < spread[1]


def test_frames_round_trip_through_npz(tmp_path: Path) -> None:
    rows = [_row("M03", [0.0, 120.0], [0.0, 121.0], [0.0, np.nan])]

    ptdb_expansion.save_frames(tmp_path / "frames.npz", rows)
    loaded = ptdb_expansion.load_frames(tmp_path / "frames.npz")

    assert [(r.entry_id, r.speaker_id, r.gold_standard) for r in loaded] == [
        ("ptdb-tug-m03-sa1", "M03", False)
    ]
    assert loaded[0].estimated_hz.tolist() == [0.0, 121.0]
    assert np.isnan(loaded[0].egg_hz[1])
