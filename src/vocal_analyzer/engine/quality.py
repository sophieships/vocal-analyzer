"""Recording-quality estimators (SNR, future clipping/saturation checks).

These metrics inform user-facing warnings only — they never gate any
analysis. Per the 2026 scientific audit (§8) and Bridge2AI Voice
Consortium (Awan et al. 2024), F0 and formants stay usable across
recording conditions; only voice-quality and HNR values are
meaningfully biased by low SNR.
"""

from __future__ import annotations

import numpy as np
import parselmouth

from vocal_analyzer.engine.voicing import is_near_voiced_time

# 30 dB is the Bridge2AI threshold below which voice-quality measures
# start to lose discriminative power. Pitch and formants stay reliable
# below this floor; the warning surfaces only the metrics that don't.
SNR_WARNING_THRESHOLD_DB = 30.0

# 25 ms frames at 50% hop are the same scale as Praat's intensity
# analysis — short enough to track per-syllable energy variation, long
# enough to smooth out single-sample noise.
_FRAME_LENGTH_S = 0.025
_HOP_LENGTH_S = 0.0125

# Below this many frames in either pool, the mean is too noisy to
# anchor an SNR estimate. The voiced-pool floor catches pure-silence
# inputs; the unvoiced-pool floor catches sustained vowels with no
# noise floor to compare against — both cases must return ``None``
# rather than a misleading number.
_MIN_FRAMES_PER_POOL = 10

# Upper clamp for the displayed SNR. Studio recordings can compute
# arbitrarily large ratios when the unvoiced pool is near digital
# silence; capping at 80 dB keeps the user-facing number sensible.
_MAX_SNR_DB = 80.0


def estimate_snr_db(
    sound: parselmouth.Sound,
    voiced_times: np.ndarray,
) -> float | None:
    """Estimate SNR from the ratio of voiced-frame to unvoiced-frame energy.

    Splits the recording into ~25 ms frames, classifies each frame as
    voiced or unvoiced by checking whether its center timestamp lies
    within the pitch tracker's voicing tolerance of any voiced frame,
    then returns ``10 * log10(mean_voiced_energy / mean_unvoiced_energy)``.
    The voiced pool approximates the speech level; the unvoiced pool
    approximates the noise floor.

    Returns ``None`` for inputs where the estimate is undefined:

    - empty / single-sample audio, or audio shorter than two frame lengths
    - fewer than ten voiced frames (treated as pure silence — no signal
      to anchor against)
    - **fewer than ten unvoiced frames** (sustained vowels with no
      silence — no noise floor to anchor against). This is the key
      reason a clean sustained-vowel recording yields ``None`` rather
      than a low SNR estimate that would misleadingly fire the noisy-
      recording warning.
    - all-zero audio in either pool (means would be ``-inf`` in log space)

    The result is clamped to ``[0, 80]`` dB. Values above 80 dB happen
    when the unvoiced pool is near digital silence; reporting raw
    triple-digit dB to a user is more confusing than informative.

    Reference: 2026 scientific audit §8; Awan et al. 2024 (Bridge2AI
    Voice Consortium).
    """
    samples = np.asarray(sound.values[0])
    sr = float(sound.sampling_frequency)

    if samples.size == 0 or sr <= 0:
        return None

    frame_size = int(_FRAME_LENGTH_S * sr)
    hop_size = int(_HOP_LENGTH_S * sr)
    if frame_size < 2 or hop_size < 1 or samples.size < 2 * frame_size:
        return None

    n_frames = 1 + (samples.size - frame_size) // hop_size
    if n_frames < _MIN_FRAMES_PER_POOL:
        return None

    frame_energies = np.empty(n_frames, dtype=np.float64)
    voiced_flags = np.empty(n_frames, dtype=bool)
    for i in range(n_frames):
        start = i * hop_size
        frame = samples[start : start + frame_size]
        # Mean-square energy: cancels with the log-domain ratio anyway,
        # and avoids an unnecessary sqrt per frame.
        frame_energies[i] = np.mean(frame * frame)
        # Use the frame center for voicing classification so frames
        # straddling a voiced/unvoiced boundary are tagged consistently
        # with how the pitch tracker would label that midpoint.
        frame_center_s = (start + frame_size / 2.0) / sr
        voiced_flags[i] = is_near_voiced_time(frame_center_s, voiced_times)

    voiced_energies = frame_energies[voiced_flags]
    unvoiced_energies = frame_energies[~voiced_flags]

    if (
        voiced_energies.size < _MIN_FRAMES_PER_POOL
        or unvoiced_energies.size < _MIN_FRAMES_PER_POOL
    ):
        return None

    mean_voiced = float(np.mean(voiced_energies))
    mean_unvoiced = float(np.mean(unvoiced_energies))
    if mean_voiced <= 0.0 or mean_unvoiced <= 0.0:
        return None

    snr_estimate = 10.0 * np.log10(mean_voiced / mean_unvoiced)
    if not np.isfinite(snr_estimate):
        return None

    clamped = max(0.0, min(float(snr_estimate), _MAX_SNR_DB))
    return round(clamped, 1)
