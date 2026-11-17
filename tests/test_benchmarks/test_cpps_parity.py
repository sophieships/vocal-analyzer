from __future__ import annotations

from pathlib import Path

import numpy as np
import parselmouth
import pytest

from benchmarks import cpps_parity


def _write_voice(path: Path, sample_rate: int, n_samples: int) -> Path:
    t = np.arange(n_samples) / sample_rate
    phase = 2 * np.pi * np.cumsum(180 + 40 * np.sin(2 * np.pi * 0.3 * t)) / sample_rate
    voice = sum(np.sin(k * phase) / k for k in range(1, 12))
    noise = np.random.default_rng(0).normal(0, 0.01, n_samples)
    parselmouth.Sound(0.2 * voice + noise, sampling_frequency=sample_rate).save(str(path), "WAV")
    return path


def test_measure_file_passes_a_recording_whose_chunks_match_praat(tmp_path: Path) -> None:
    # 16 kHz, 2.5001 s: an odd 10 kHz resample count, so no window ties.
    path = _write_voice(tmp_path / "voice.wav", 16_000, 40_002)

    row = cpps_parity.measure_file("voice", path, chunk_sizes=(5000, 300))

    assert row["window_ties"] is False
    assert row["grid_equal"] is True
    assert row["passed"] is True
    for result in row["chunked"]:
        assert result["frames_over_float_noise"] == 0
        assert result["stored_cpps_db"] == row["praat_stored_cpps_db"]


@pytest.mark.parametrize(
    ("signal_class", "mean_delta_db", "passes"),
    [
        ("no ties", 0.004, True),
        ("no ties", -0.006, False),
        ("ties", -0.006, True),
        ("ties", 0.096, True),
        ("ties", -0.15, False),
        ("tones", 0.573, True),
        ("tones", 0.65, False),
    ],
)
def test_each_class_has_its_own_mean_gate(
    signal_class: str, mean_delta_db: float, passes: bool
) -> None:
    assert (
        cpps_parity.passes_mean_gate(signal_class=signal_class, mean_delta_db=mean_delta_db)
        is passes
    )


def test_measure_sound_passes_silence_with_no_stored_value_on_either_side() -> None:
    sound = parselmouth.Sound(np.zeros(48_000), sampling_frequency=16_000)

    row = cpps_parity.measure_sound("silence", sound, chunk_sizes=(300,))

    assert row["praat_stored_cpps_db"] is None
    assert row["passed"] is True
    for result in row["chunked"]:
        assert result["stored_cpps_db"] is None
        assert result["mean_delta_db"] is None


def test_measure_sound_skips_a_recording_shorter_than_the_window() -> None:
    sound = parselmouth.Sound(np.ones(800), sampling_frequency=16_000)

    row = cpps_parity.measure_sound("50 ms", sound, chunk_sizes=(300,))

    assert row["class"] == "shorter than the window"
    assert row["chunked"] == []
    assert "skipped: shorter than the window" in cpps_parity.render_markdown([row])


def test_measure_sound_classifies_a_half_sample_window_start_as_a_tie() -> None:
    # 501 samples at 10 kHz: Praat's window shrinks to the 50.1 ms recording and
    # starts half a sample before the first sample's center.
    sound = parselmouth.Sound(np.ones(501), sampling_frequency=10_000)

    assert cpps_parity.measure_sound("501", sound, chunk_sizes=(300,))["window_ties"] is True


def test_measure_tone_holds_a_pure_tone_to_the_tone_bound() -> None:
    row = cpps_parity.measure_tone("constant-12s", chunk_sizes=(5000,))

    assert row["class"] == "tones"
    assert row["passed"] is True


def _row(
    label: str,
    passed: bool,
    *,
    signal_class: str = "no ties",
    mean_delta_db: float | None = None,
    stored_cpps_db: float | None = None,
) -> dict[str, object]:
    return {
        "label": label,
        "sample_rate": 16_000,
        "duration_s": 3.0,
        "frames": 1451,
        "window_ties": signal_class != "no ties",
        "class": signal_class,
        "grid_equal": True,
        "praat_stored_cpps_db": 7.0,
        "chunked": [
            {
                "chunk_frames": 300,
                "max_frame_delta_db": 0.0,
                "frames_over_float_noise": 0,
                "mean_delta_db": mean_delta_db
                if mean_delta_db is not None
                else (0.0 if passed else 0.01),
                "stored_cpps_db": stored_cpps_db
                if stored_cpps_db is not None
                else (7.0 if passed else 7.01),
                "passed": passed,
            }
        ],
        "passed": passed,
    }


def test_render_markdown_lists_failing_recordings_first() -> None:
    table = cpps_parity.render_markdown([_row("a-passing", True), _row("b-failing", False)])

    body = table.splitlines()[2:]
    assert body[0].startswith("| b-failing") and body[0].endswith("| FAIL |")
    assert body[1].startswith("| a-passing") and body[1].endswith("| pass |")


def test_render_summary_reports_each_class_against_its_tolerance() -> None:
    rows = [
        _row("odd-a", True, mean_delta_db=2e-7, stored_cpps_db=7.0),
        _row("odd-b", False, mean_delta_db=-0.006, stored_cpps_db=6.99),
        _row("tie-a", True, signal_class="ties", mean_delta_db=-0.048, stored_cpps_db=6.95),
        _row("tie-b", True, signal_class="ties", mean_delta_db=0.03, stored_cpps_db=7.0),
        _row("tone", True, signal_class="tones", mean_delta_db=0.573, stored_cpps_db=9.93),
    ]

    body = cpps_parity.render_summary(rows).splitlines()[2:]

    assert body == [
        "| no ties | 300 | 2 | 0.005 | 6.0e-03 | 1 | 1 |",
        "| ties | 300 | 2 | 0.1 | 4.8e-02 | 1 | 0 |",
        "| tones | 300 | 1 | 0.6 | 5.7e-01 | 1 | 0 |",
    ]
