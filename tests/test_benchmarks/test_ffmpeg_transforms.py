from __future__ import annotations

import shutil
from pathlib import Path

import numpy as np
import parselmouth
import pytest

from benchmarks import ffmpeg_transforms


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")
@pytest.mark.parametrize("sample_rate", [16_000, 44_100])
def test_pitch_shift_keeps_the_input_rate_and_scales_f0(tmp_path: Path, sample_rate: int) -> None:
    time = np.arange(sample_rate * 2) / sample_rate
    source = tmp_path / "tone.wav"
    parselmouth.Sound(0.5 * np.sin(2 * np.pi * 200.0 * time), sampling_frequency=sample_rate).save(
        str(source), parselmouth.SoundFileFormat.WAV
    )
    output = tmp_path / "shifted.wav"

    ffmpeg_transforms.pitch_shift(source, output, ratio=1.5)

    shifted = parselmouth.Sound(str(output))
    assert shifted.sampling_frequency == sample_rate
    assert shifted.get_total_duration() == pytest.approx(2.0, abs=0.05)
    f0 = shifted.to_pitch().selected_array["frequency"]
    assert float(np.median(f0[f0 > 0])) == pytest.approx(300.0, rel=0.02)
