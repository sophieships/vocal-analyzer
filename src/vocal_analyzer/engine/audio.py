"""Audio loading and validation."""

from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import parselmouth

from vocal_analyzer.models.results import AudioInfo

SUPPORTED_EXTENSIONS = {".wav", ".mp3", ".aiff", ".aif"}
MIN_DURATION_SECONDS = 1.0
RECOMMENDED_MIN_DURATION = 5.0
PREPROCESS_TARGET_HZ = 16_000


class AudioLoadError(Exception):
    """Failed to load an audio file."""


class AudioTooShortError(Exception):
    """Audio file is shorter than the minimum recommended duration."""


class UnusableAudioError(Exception):
    """Audio cannot be analyzed reliably."""


def load_audio(path: Path) -> parselmouth.Sound:
    """Load an audio file via parselmouth (Praat).

    Supports WAV, MP3, and AIFF formats.
    """
    path = Path(path)

    if not path.exists():
        raise AudioLoadError(f"File not found: {path}")

    if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
        raise AudioLoadError(
            f"Unsupported format '{path.suffix}'. "
            f"Supported: {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
        )

    try:
        sound = parselmouth.Sound(str(path))
        if sound.n_channels > 1:
            sound = sound.convert_to_mono()
        return sound
    except (OSError, parselmouth.PraatError) as e:
        raise AudioLoadError(f"Failed to load '{path.name}': {e}") from e


def preprocess_audio(sound: parselmouth.Sound) -> parselmouth.Sound:
    """Downsample to 16 kHz when the source sample rate is higher.

    16 kHz is the minimum for full analysis (formants, voice quality) and
    sufficient because all measured frequencies fall below the 8 kHz Nyquist.
    Praat internally resamples to 2 x max_formant (~11 kHz) anyway.

    Audio already at or below 16 kHz passes through unchanged — no upsampling.
    """
    if sound.sampling_frequency > PREPROCESS_TARGET_HZ:
        return sound.resample(PREPROCESS_TARGET_HZ, 50)
    return sound


def validate_audio(sound: parselmouth.Sound, file_path: Path) -> AudioInfo:
    """Validate audio and return metadata.

    Raises if the recording is structurally invalid or too short to analyze.
    """
    duration = sound.get_total_duration()
    sample_rate = int(sound.sampling_frequency)
    num_channels = sound.n_channels
    values = np.asarray(sound.values)

    if values.size == 0:
        raise UnusableAudioError("Recording is empty and cannot be analyzed.")
    if not np.isfinite(values).all():
        raise UnusableAudioError(
            "Recording contains non-finite sample values and cannot be analyzed."
        )

    if duration < MIN_DURATION_SECONDS:
        raise AudioTooShortError(
            f"Recording is {duration:.1f}s — too short to analyze. "
            f"Minimum is {MIN_DURATION_SECONDS}s."
        )

    try:
        mtime = os.path.getmtime(file_path)
        recording_date: str | None = datetime.fromtimestamp(mtime, tz=UTC).isoformat()
    except OSError:
        recording_date = None

    return AudioInfo(
        duration_seconds=round(duration, 2),
        sample_rate=sample_rate,
        num_channels=num_channels,
        file_path=str(file_path),
        recording_date=recording_date,
    )
