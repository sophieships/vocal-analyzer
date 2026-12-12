"""Recording-quality estimators (SNR, clipping/saturation checks).

These metrics inform user-facing warnings only — they never gate any
analysis. Per the 2026 scientific audit (§8) and Bridge2AI Voice
Consortium (Awan et al. 2024), F0 and formants stay usable across
recording conditions; only voice-quality and HNR values are
meaningfully biased by low SNR.
"""

from __future__ import annotations

import math

import numpy as np
import parselmouth

from vocal_analyzer.engine.voicing import is_near_voiced_time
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

# A run of samples at the rail counts as clipping only when it lasts at least
# this long (and at least 2 samples). At 96 and 192 kHz the samples beside a
# smooth low-pitched crest round onto the rail in pairs or threes; 40 us is
# 2 samples up to 50 kHz, 4 at 96 kHz and 8 at 192 kHz. Chosen on constructed
# signals, not cited; docs/validation-method-changes.md records the check.
_MIN_CLIP_RUN_US = 40

# 25 ms frames at 50% hop are the same scale as Praat's intensity
# analysis — short enough to track per-syllable energy variation, long
# enough to smooth out single-sample noise.
_FRAME_LENGTH_S = 0.025
_HOP_LENGTH_S = 0.0125

# Below this many frames in either pool, the estimate is too noisy
# to anchor. The voiced-pool floor catches pure-silence inputs; the
# unvoiced-pool floor catches sustained vowels where there is no
# silence to compute a noise-floor percentile against — both cases
# must return ``None`` rather than a misleading number.
_MIN_FRAMES_PER_POOL = 10

# Upper clamp for the displayed SNR. Studio recordings can compute
# arbitrarily large ratios when the unvoiced pool is near digital
# silence; capping at 80 dB keeps the user-facing number sensible.
_MAX_SNR_DB = 80.0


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
    samples = np.asarray(sound.values[0])
    if samples.size == 0:
        return 0.0
    min_run = max(2, math.ceil(sound.sampling_frequency * _MIN_CLIP_RUN_US / 1_000_000))
    plateau_mask = np.zeros(samples.size, dtype=bool)
    # Each rail is the extreme sample even when a DC offset puts it on the other side of
    # zero. An extreme at exactly zero is digital silence, not a rail.
    for rail in (float(np.max(samples)), float(np.min(samples))):
        if rail == 0.0:
            continue
        padded = np.zeros(samples.size + 2, dtype=bool)
        padded[1:-1] = np.isclose(samples, rail, atol=1e-8)
        edges = np.flatnonzero(padded[1:] != padded[:-1])
        for start, stop in zip(edges[::2], edges[1::2], strict=True):
            if stop - start >= min_run:
                plateau_mask[start:stop] = True
    return round(float(np.mean(plateau_mask)), 6)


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

    if audio_info is not None:
        active = voiced_energies[voiced_energies > 0]
        if active.size >= _MIN_FRAMES_PER_POOL:
            lower, upper = np.percentile(10 * np.log10(active), [25, 75])
            audio_info.spl_stability_db = round(float(upper - lower), 1)

    if voiced_energies.size < _MIN_FRAMES_PER_POOL or unvoiced_energies.size < _MIN_FRAMES_PER_POOL:
        return None

    mean_voiced = float(np.mean(voiced_energies))
    if mean_voiced <= 0.0:
        return None

    # 10th percentile of *non-zero* unvoiced-frame energies: the
    # min-statistics noise-floor estimate (see docstring for why the
    # mean of the whole unvoiced pool overestimates noise on clean
    # speech). Zero-energy frames come from digital silence padding
    # (common in RAVDESS / trimmed corpora) and would drag p10 to 0 for
    # any recording with >10% padded silence — we filter them out
    # because they don't represent any measurable ambient noise.
    positive_unvoiced = unvoiced_energies[unvoiced_energies > 0.0]
    if positive_unvoiced.size < _MIN_FRAMES_PER_POOL:
        # The unvoiced pool is dominated by digital silence. The true
        # noise floor is below the quantization floor — report the
        # upper clamp (clean studio) rather than a misleading None.
        # Caveat: a recording that was hard-gated by upstream noise
        # suppression also lands here, even if its residual content is
        # noisy. We treat that as "clean enough" since the user can no
        # longer measure the suppressed noise floor anyway.
        return _MAX_SNR_DB
    noise_floor = float(np.percentile(positive_unvoiced, 10))
    if audio_info is not None:
        audio_info.noise_floor_dbfs = round(10 * math.log10(noise_floor), 1)
    # noise_floor > 0 is guaranteed: positive_unvoiced is filtered to
    # strictly positive energies, and np.percentile of a strictly
    # positive array is strictly positive.
    snr_estimate = 10.0 * np.log10(mean_voiced / noise_floor)
    if not np.isfinite(snr_estimate):
        return None

    clamped = max(0.0, min(float(snr_estimate), _MAX_SNR_DB))
    return round(clamped, 1)
