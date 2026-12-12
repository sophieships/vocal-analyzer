"""Recording-quality estimators (SNR, clipping/saturation checks).

These metrics inform user-facing warnings only — they never gate any
analysis. Per the 2026 scientific audit (§8) and Bridge2AI Voice
Consortium (Awan et al. 2024), F0 and formants stay usable across
recording conditions; only voice-quality and HNR values are
meaningfully biased by low SNR.
"""

from __future__ import annotations

import numpy as np
import parselmouth

from vocal_analyzer.engine.saved import measure, optional
from vocal_analyzer.models.results import AudioInfo

# 30 dB is the Bridge2AI threshold below which voice-quality measures
# start to lose discriminative power. Pitch and formants stay reliable
# below this floor; the warning surfaces only the metrics that don't.
SNR_WARNING_THRESHOLD_DB = 30.0
# Empirically tuned, not cited: warn once ~0.1% of samples are at full scale.
# Clipping is hard saturation, so even a small clipped fraction injects
# broadband harmonic distortion that biases spectral/voice-quality estimates;
# the threshold is deliberately sensitive rather than derived from a source.
# The warn/no-warn boundary is pinned (by symbol, not literal) by
# test_engine/test_measurement_warnings.py::test_build_measurement_warnings_boundary
# and exercised on a clipped fixture by test_engine/test_quality.py. Listed in
# docs/validation.md among the uncited-but-tested thresholds.
CLIPPING_WARNING_FRACTION = 0.001


def estimate_clipping_fraction(sound: parselmouth.Sound) -> float:
    """Return the fraction of mono samples pinned at either waveform rail.

    The estimate is intentionally simple and deterministic: it counts runs of
    consecutive samples at the recording's positive peak and at its negative
    peak that last at least 40 microseconds and at least 2 samples (2 samples
    up to 50 kHz, 4 at 96 kHz, 8 at 192 kHz). That catches flat-topped clips
    without flagging a clean sine wave whose crest lands on one sample, or on
    a few neighboring samples at a high sample rate. It is a recording-quality
    warning cue, not a repair step or a complete clipping detector.

    A sample is at the rail within numpy's ``isclose`` tolerance (1e-8 plus
    0.001% of the rail), where the rail is the recording's extreme sample. A
    plateau stays one run only while every sample on it stays that close to
    the extreme, so 16-bit dither added after a clip below full scale breaks
    it into short runs. The two rails are found separately because
    they differ in magnitude: 16-bit PCM loads as +32767/32768 and -1.0.
    Under a DC offset both rails can sit on the same side of zero, and each is
    still checked; a rail at exactly zero is skipped, so a run of digital
    silence at a non-negative recording's minimum is not counted.
    """
    return float(measure("clipping", sound.values[0], (), sound.sampling_frequency)[0])


def estimate_snr_db(
    sound: parselmouth.Sound,
    voiced_times: np.ndarray,
    *,
    audio_info: AudioInfo | None = None,
) -> float | None:
    """Estimate SNR from voiced-frame energy vs. a noise-floor estimate.

    When supplied, audio_info receives the measurable noise floor and the
    interquartile range of nonzero voiced frame levels from the same pools.

    Splits the recording into ~25 ms frames, classifies each frame as
    voiced or unvoiced via the pitch tracker's voicing tolerance, then
    returns ``10 * log10(mean_voiced_energy / noise_floor_energy)`` where
    the noise floor is the **10th percentile of unvoiced-frame energies**
    (a minimum-statistics noise estimate in the spirit of Martin 2001).

    Why the 10th percentile and not the mean of unvoiced frames:
    voiceless consonants (/s/, /f/, /t/, /k/ …) are *speech*, not noise,
    but the pitch tracker tags them as unvoiced. Averaging across the
    whole unvoiced pool pulls the "noise" estimate up to the level of
    voiceless fricatives, which makes every clean studio recording look
    like a 10-15 dB environment. Taking the bottom decile selects the
    genuinely silent frames (inter-word pauses, breaths, pre/post-speech
    silence) — those are the frames that actually capture the ambient
    noise floor.

    Returns ``None`` for inputs where the estimate is undefined:

    - empty / single-sample audio, or audio shorter than two frame lengths
    - fewer than ten voiced frames (treated as pure silence — no signal
      to anchor against)
    - **fewer than ten unvoiced frames** (sustained vowels with no
      silence — no noise floor to anchor against). This is the key
      reason a clean sustained-vowel recording yields ``None`` rather
      than a low SNR estimate that would misleadingly fire the noisy-
      recording warning.
    - all-zero audio (signal energy ``0`` → ``-inf`` in log space)

    When the non-zero unvoiced pool is too small to estimate a
    percentile (e.g., a clean recording with heavy digital-silence
    padding), the function returns the upper clamp ``80`` dB — the
    recording is cleaner than the quantization floor, so a "noisy"
    warning would be wrong.

    The result is clamped to ``[0, 80]`` dB. Values above 80 dB happen
    when the unvoiced pool is near digital silence; reporting raw
    triple-digit dB to a user is more confusing than informative.

    Reference: 2026 scientific audit §8; Awan et al. 2024 (Bridge2AI
    Voice Consortium); Martin 2001 (minimum statistics noise estimation).
    """
    snr, noise, stability = measure(
        "levels", sound.values[0], voiced_times, sound.sampling_frequency
    )
    if audio_info is not None:
        if not np.isnan(stability):
            audio_info.spl_stability_db = float(stability)
        if not np.isnan(noise):
            audio_info.noise_floor_dbfs = float(noise)
    return optional(snr)
