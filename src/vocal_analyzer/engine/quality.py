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

# 30 dB is the Bridge2AI threshold below which voice-quality measures
# start to lose discriminative power. Pitch and formants stay reliable
# below this floor; the warning surfaces only the metrics that don't.
SNR_WARNING_THRESHOLD_DB = 30.0

# 25 ms frames at 50% hop are the same scale as Praat's intensity
# analysis — short enough to track per-syllable energy variation, long
# enough to smooth out single-sample noise.
_FRAME_LENGTH_S = 0.025
_HOP_LENGTH_S = 0.0125


def estimate_snr_db(sound: parselmouth.Sound) -> float | None:
    """Approximate signal-to-noise ratio from long-term frame energies.

    Computes RMS energy over short (~25 ms) frames, log-transforms, and
    returns p90 - p10 of the resulting distribution. The intuition: in
    a recording with speech and silence, the highest-energy frames are
    speech and the lowest-energy frames are noise; their separation in
    dB is a coarse SNR estimate.

    This is a **long-term energy approximation**, not a true
    speech-vs-noise SNR. It will overestimate for sustained vowels
    (no silence to anchor the noise floor) and underestimate for
    utterances with long unvoiced gaps. That's acceptable for a coarse
    warning threshold but must not be confused with a clinical-grade
    measurement.

    Returns ``None`` for degenerate inputs:
    - empty / single-sample audio
    - audio shorter than two frame lengths
    - all-zero audio (no signal)

    Reference: 2026 scientific audit §8; Awan et al. 2024 (Bridge2AI
    Voice Consortium); Deliyski et al. 2005.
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
    if n_frames < 10:
        # Too few frames for the percentile difference to be meaningful;
        # would produce a noisy estimate that gives users the wrong idea.
        return None

    frame_energies = np.empty(n_frames, dtype=np.float64)
    for i in range(n_frames):
        start = i * hop_size
        frame = samples[start : start + frame_size]
        # Use mean-square instead of RMS to keep the log-domain math
        # additive; the absolute scale washes out in the percentile
        # difference anyway.
        frame_energies[i] = np.mean(frame * frame)

    # Drop zero-energy frames to avoid -inf in the log transform.
    nonzero = frame_energies[frame_energies > 0]
    if nonzero.size < 10:
        return None

    log_energies = 10.0 * np.log10(nonzero)
    p10, p90 = np.percentile(log_energies, [10, 90])
    snr_estimate = float(p90 - p10)

    # The percentile difference is in dB by construction (log10 * 10).
    # Clamp to a sensible display range so a single noisy frame can't
    # produce nonsense values.
    if not np.isfinite(snr_estimate):
        return None
    return round(max(0.0, snr_estimate), 1)
