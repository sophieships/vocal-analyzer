"""Tests for direct audio validation helpers."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import parselmouth
import pytest

from vocal_analyzer.engine.audio import UnusableAudioError, validate_audio


def test_validate_audio_rejects_empty_sound() -> None:
    sound = parselmouth.Sound(np.array([]), sampling_frequency=44_100)

    with pytest.raises(UnusableAudioError, match="empty"):
        validate_audio(sound, Path("empty.wav"))


def test_validate_audio_rejects_non_finite_samples() -> None:
    sound = parselmouth.Sound(np.full(44_100, np.nan), sampling_frequency=44_100)

    with pytest.raises(UnusableAudioError, match="non-finite"):
        validate_audio(sound, Path("nan.wav"))
