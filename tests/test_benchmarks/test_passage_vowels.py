from pathlib import Path

import parselmouth
import pytest

from benchmarks.passage_vowels import sample
from tests.helpers.streaming_audio import vowel_like_harmonic


def test_sample_pairs_burg_and_harmonics_only_for_stressed_vowels(tmp_path: Path) -> None:
    fixture = vowel_like_harmonic(f0_hz=180.0, formants_hz=(550.0, 1700.0, 2700.0))
    audio = tmp_path / "vowels.wav"
    parselmouth.Sound(fixture.samples.astype(float), fixture.sample_rate_hz).save(str(audio), "WAV")
    text = """name syl ; stress 0 ;
name syl ; stress 1 ;
name eh ; end 0.4 ;
name ah ; end 0.9 ;
"""

    [(label, (f1, f2, f3), hz, levels)] = sample(audio, text)

    assert label == "ah"
    assert 0 < f1 < f2 < f3
    assert hz[levels.argmax()] == pytest.approx(540.0, abs=1)
