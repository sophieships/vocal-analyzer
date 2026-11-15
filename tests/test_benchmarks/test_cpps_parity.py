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
    ("window_ties", "mean_delta_db", "passes"),
    [
        (False, 0.004, True),
        (False, -0.006, False),
        (True, -0.006, True),
        (True, 0.096, True),
        (True, -0.15, False),
    ],
)
def test_window_tie_recordings_have_a_wider_mean_gate(
    window_ties: bool, mean_delta_db: float, passes: bool
) -> None:
    assert (
        cpps_parity.passes_mean_gate(window_ties=window_ties, mean_delta_db=mean_delta_db) is passes
    )


def _row(
    label: str,
    passed: bool,
    *,
    window_ties: bool = False,
    mean_delta_db: float | None = None,
    stored_cpps_db: float | None = None,
) -> dict[str, object]:
    return {
        "label": label,
        "sample_rate": 16_000,
        "duration_s": 3.0,
        "frames": 1451,
        "window_ties": window_ties,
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


def test_render_summary_reports_each_window_tie_class_against_its_tolerance() -> None:
    rows = [
        _row("odd-a", True, mean_delta_db=2e-7, stored_cpps_db=7.0),
        _row("odd-b", False, mean_delta_db=-0.006, stored_cpps_db=6.99),
        _row("tie-a", True, window_ties=True, mean_delta_db=-0.048, stored_cpps_db=6.95),
        _row("tie-b", True, window_ties=True, mean_delta_db=0.03, stored_cpps_db=7.0),
    ]

    body = cpps_parity.render_summary(rows).splitlines()[2:]

    assert body == [
        "| no | 300 | 2 | 0.005 | 6.0e-03 | 1 | 1 |",
        "| yes | 300 | 2 | 0.1 | 4.8e-02 | 1 | 0 |",
    ]
