"""Fundamental frequency (F0) extraction and statistics."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import parselmouth

from vocal_analyzer.models.results import PitchResult


@dataclass
class VoicedFrameInfo:
    """Information about voiced frames, shared with other analysis modules."""

    voiced_times: np.ndarray  # timestamps of voiced frames
    voiced_mask: np.ndarray  # boolean mask over all frames
    total_frames: int


def extract_pitch(
    sound: parselmouth.Sound,
    pitch_floor: float = 75.0,
    pitch_ceiling: float = 600.0,
) -> tuple[PitchResult, VoicedFrameInfo]:
    """Extract F0 statistics from a sound.

    Returns the pitch result and voiced frame info (used by formant extraction
    to sample only at voiced time points).
    """
    pitch = sound.to_pitch_ac(
        pitch_floor=pitch_floor,
        pitch_ceiling=pitch_ceiling,
        very_accurate=True,
    )

    pitch_values = pitch.selected_array["frequency"]
    voiced_mask = pitch_values > 0
    voiced_values = pitch_values[voiced_mask]

    if len(voiced_values) == 0:
        return (
            PitchResult(
                mean=0.0,
                median=0.0,
                min=0.0,
                max=0.0,
                std_dev=0.0,
                range=0.0,
                percentage_voiced=0.0,
                std_dev_semitones=None,
            ),
            VoicedFrameInfo(
                voiced_times=np.array([]),
                voiced_mask=voiced_mask,
                total_frames=len(pitch_values),
            ),
        )

    # Collect timestamps of voiced frames for formant sampling
    voiced_times = np.array([
        pitch.get_time_from_frame_number(i + 1)
        for i, is_voiced in enumerate(voiced_mask)
        if is_voiced
    ])

    percentage_voiced = len(voiced_values) / len(pitch_values)
    std_dev_semitones = _std_dev_semitones(voiced_values)

    result = PitchResult(
        mean=round(float(np.mean(voiced_values)), 1),
        median=round(float(np.median(voiced_values)), 1),
        min=round(float(np.min(voiced_values)), 1),
        max=round(float(np.max(voiced_values)), 1),
        std_dev=round(float(np.std(voiced_values)), 1),
        range=round(float(np.max(voiced_values) - np.min(voiced_values)), 1),
        percentage_voiced=round(percentage_voiced, 3),
        std_dev_semitones=round(std_dev_semitones, 2),
    )

    voiced_info = VoicedFrameInfo(
        voiced_times=voiced_times,
        voiced_mask=voiced_mask,
        total_frames=len(pitch_values),
    )

    return result, voiced_info


def _std_dev_semitones(voiced_values: np.ndarray) -> float:
    """Return pitch variability on a semitone scale around the median F0."""
    if len(voiced_values) == 0:
        return 0.0

    median_f0 = float(np.median(voiced_values))
    if median_f0 <= 0:
        return 0.0

    semitone_values = 12 * np.log2(voiced_values / median_f0)
    return float(np.std(semitone_values))
