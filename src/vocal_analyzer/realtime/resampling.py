"""Stateful streaming decimation for realtime formant analysis.

The browser streams PCM at ``audioContext.sampleRate`` (typically 48 kHz, some
devices 44.1 kHz). Formant/LPC analysis wants ~16 kHz: the offline engine
preprocesses every recording to 16 kHz (``engine.audio.PREPROCESS_TARGET_HZ``)
because 8 kHz Nyquist covers all measured formants, and an LPC order tuned for
0-8 kHz (~18) is right for formants — whereas order ~50 over a native 0-24 kHz
band is both far more expensive and produces spurious high-frequency roots.

``StreamingDecimator`` converts the live stream to 16 kHz once, at ingest, with
proper anti-aliasing and **inter-chunk continuity**: it carries the FIR filter's
input tail and the fractional resample position across ``process`` calls, so
decimating a stream chunk-by-chunk yields exactly the same output as decimating
it whole — no discontinuity at chunk seams. A numpy windowed-sinc FIR is used
(no new dependency; the FIR state is just the trailing input samples), which
matches the numpy-only style of the rest of ``realtime/``.
"""

from __future__ import annotations

import numpy as np

RESONANCE_ANALYSIS_RATE_HZ = 16_000

# Passband edge as a fraction of the target Nyquist. 0.85 keeps the whole
# formant band (F1-F3, resonance ceiling 5.5 kHz) well inside the passband while
# leaving room for the transition to fall below the 8 kHz target Nyquist, so no
# aliasing folds back into the measured band.
_PASSBAND_FRACTION = 0.85
_DEFAULT_NUM_TAPS = 201


def _design_lowpass(num_taps: int, cutoff_norm: float) -> np.ndarray:
    """A Blackman-windowed sinc low-pass, normalized to unit DC gain.

    ``cutoff_norm`` is the -6 dB cutoff as a fraction of the *input* Nyquist.
    """
    positions = np.arange(num_taps, dtype=np.float64) - (num_taps - 1) / 2.0
    taps = cutoff_norm * np.sinc(cutoff_norm * positions)
    taps *= np.blackman(num_taps)
    taps /= np.sum(taps)
    return taps


class StreamingDecimator:
    """Anti-aliasing rational resampler with cross-chunk continuity.

    Handles arbitrary source rates (48 kHz integer-decimates by 3; 44.1 kHz and
    others resample rationally). When the source is already at or below the
    target rate the decimator is an identity pass-through (matching the offline
    engine, which never upsamples).
    """

    def __init__(
        self,
        *,
        source_rate_hz: int,
        target_rate_hz: int = RESONANCE_ANALYSIS_RATE_HZ,
        num_taps: int = _DEFAULT_NUM_TAPS,
    ) -> None:
        if isinstance(source_rate_hz, bool) or not isinstance(source_rate_hz, int):
            raise ValueError("source_rate_hz must be an integer")
        if isinstance(target_rate_hz, bool) or not isinstance(target_rate_hz, int):
            raise ValueError("target_rate_hz must be an integer")
        if source_rate_hz <= 0 or target_rate_hz <= 0:
            raise ValueError("sample rates must be positive")
        if num_taps < 3:
            raise ValueError("num_taps must be at least 3")
        self.source_rate_hz = source_rate_hz
        self.target_rate_hz = min(target_rate_hz, source_rate_hz)
        self._identity = self.target_rate_hz == self.source_rate_hz
        if self._identity:
            return
        self._step = self.source_rate_hz / self.target_rate_hz
        num_taps |= 1  # force odd for a symmetric (linear-phase) filter
        cutoff_norm = _PASSBAND_FRACTION * self.target_rate_hz / self.source_rate_hz
        self._taps = _design_lowpass(num_taps, cutoff_norm)
        # FIR state: the trailing input samples needed to filter the next chunk
        # with full context (no zero-padding transient at the seam).
        self._fir_tail = np.zeros(num_taps - 1, dtype=np.float64)
        # Resample state: filtered samples not yet consumed, and the fractional
        # read position within them.
        self._carry = np.zeros(0, dtype=np.float64)
        self._pos = 0.0

    @property
    def output_rate_hz(self) -> int:
        return self.target_rate_hz

    @property
    def is_identity(self) -> bool:
        return self._identity

    def process(self, samples: np.ndarray) -> np.ndarray:
        """Decimate one input chunk, continuing seamlessly from the last call."""
        mono = np.asarray(samples, dtype=np.float64).ravel()
        if self._identity:
            return mono.astype(np.float32)
        if mono.size == 0:
            return np.zeros(0, dtype=np.float32)

        # Anti-alias FIR with carried state: 'valid' convolution over
        # tail + chunk yields exactly len(mono) fully-supported output samples.
        buffered = np.concatenate([self._fir_tail, mono])
        filtered = np.convolve(buffered, self._taps, mode="valid")
        self._fir_tail = buffered[-(len(self._taps) - 1) :]

        # Linear-interpolation resample with a carried fractional read head.
        # After anti-aliasing the signal is band-limited well below the output
        # Nyquist, so linear interpolation's residual imaging is negligible in
        # the formant band; for integer ratios (48k -> 16k, step 3) it reduces to
        # exact striding.
        stream = np.concatenate([self._carry, filtered])
        limit = len(stream) - 1
        # Read-head positions pos, pos + step, (pos + step) + step, ...: add.accumulate
        # adds one step at a time, so every position equals the one a scalar
        # ``pos += step`` loop reaches. The first position whose integer part
        # reaches ``limit`` is carried to the next chunk.
        steps = np.full(int(np.ceil((limit - self._pos) / self._step)) + 2, self._step)
        steps[0] = self._pos
        positions = np.add.accumulate(steps)
        count = int(np.searchsorted(np.floor(positions), limit))
        indices = positions[:count].astype(np.int64)
        fractions = positions[:count] - indices
        outputs: np.ndarray = stream[indices] * (1.0 - fractions) + stream[indices + 1] * fractions
        pos = float(positions[count])
        keep = min(int(pos), len(stream))
        self._carry = stream[keep:]
        self._pos = pos - keep
        return outputs.astype(np.float32)
