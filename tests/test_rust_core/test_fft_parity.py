"""The Rust rfft and irfft reproduce np.fft (pocketfft) to rounding at every live length.

NumPy's pocketfft factors each length into radices 2 to 7 with a real-input algorithm;
the port runs a complex radix-2 transform for powers of two and Bluestein's chirp
convolution (three radix-2 transforms of the power of two M >= 2n - 1) for every other
length. The orders differ, so the outputs differ by rounding. Higham's bound for a
Cooley-Tukey transform of length M with twiddles accurate to u (Accuracy and Stability
of Numerical Algorithms, Thm 24.2) is ||y_hat - y||_2 <= log2(M) * eta * ||y||_2 with
eta = u + gamma_4 * (sqrt(2) + u), about 6.7u, so 7u per transform. One output's error is
at most the norm of all of them. The tolerance on every output bin is therefore

    C * log2(M) * u * ||y||_2,  u = 2**-53,

with ||y||_2 the transform's exact output norm (sqrt(n) * ||x||_2 for rfft by Parseval,
||X||_2 / sqrt(n) for irfft of the full Hermitian spectrum X) and C = 7 per transform
on each side: 14 for powers of two (one transform each), 28 for Bluestein (three
transforms here, one in pocketfft), where M is Bluestein's length.

Measured on macOS arm64 (NumPy 2.4.4) over the 4,650 live transforms below (every
warming-up length and every tenth full-length frame of each call site, on all 40 replay
streams and the 10 decimated 16 kHz streams), the largest error is 1.43% of its bound
for Bluestein lengths, 1.16% for the zero-padded powers of two and 0.61% for irfft. On
every fifth stream, 86% of rfft bins and 73% of irfft outputs differ in their last bits.
The DC bin and an even n's Nyquist bin have exactly zero imaginary parts in both.
"""

from __future__ import annotations

import math

import numpy as np
import pytest
import vocal_analyzer_core

from tests.test_rust_core.foundation_frames import (
    analyzer_windows,
    decimated,
    twenty_ms_streams,
)
from tests.test_rust_core.replay import ReplayStream, replay_streams
from vocal_analyzer.realtime.analyzer import (
    PITCH_WINDOW_S,
    QUALITY_WINDOW_S,
    SIBILANT_FRAME_S,
)

UNIT_ROUNDOFF = 2.0**-53
PER_TRANSFORM = 7.0

# Full window lengths at each live rate (round(duration * rate)), and the power-of-two
# autocorrelation sizes 1 << (2L - 1).bit_length() that pitch.py derives from the pitch
# and quality windows. Listed in rust/crates/vocal-core/src/fft.rs.
FULL_LENGTHS = {
    16_000: {"pitch": 1280, "quality": 1920, "sibilant": 400},
    44_100: {"pitch": 3528, "quality": 5292, "sibilant": 1102},
    48_000: {"pitch": 3840, "quality": 5760, "sibilant": 1200},
}
AUTOCORRELATION_SIZES = {16_000: (4096, 4096), 44_100: (8192, 16384), 48_000: (8192, 16384)}
DURATIONS = (PITCH_WINDOW_S, QUALITY_WINDOW_S, SIBILANT_FRAME_S)


def _transform_length(n: int) -> int:
    return n if n & (n - 1) == 0 else 1 << (2 * n - 1).bit_length()


def _constant(n: int) -> float:
    return 2 * PER_TRANSFORM if n & (n - 1) == 0 else 4 * PER_TRANSFORM


def _bound(n: int, output_norm: float) -> float:
    m = _transform_length(n)
    return _constant(n) * max(math.log2(m), 1.0) * UNIT_ROUNDOFF * output_norm


def rfft_error_ratio(frame: np.ndarray, n: int) -> float:
    """The largest bin error over its bound; also checks dtype, shape and real bins."""
    expected = np.fft.rfft(frame, n=n)
    actual = vocal_analyzer_core.rfft(frame, n=n)
    assert actual.dtype == np.complex128 and actual.shape == expected.shape
    assert actual[0].imag == 0.0 and (n % 2 or actual[-1].imag == 0.0)
    padded = np.zeros(n)
    padded[: min(n, len(frame))] = frame[:n]
    bound = _bound(n, math.sqrt(n) * float(np.linalg.norm(padded)))
    error = float(np.max(np.abs(actual - expected)))
    return error / bound if bound else error


def irfft_error_ratio(spectrum: np.ndarray, n: int) -> float:
    """The largest output error over its bound; also checks dtype and shape."""
    expected = np.fft.irfft(spectrum, n=n)
    actual = vocal_analyzer_core.irfft(spectrum, n=n)
    assert actual.dtype == np.float64 and actual.shape == expected.shape
    # The full Hermitian spectrum's norm: every bin but DC and an even n's Nyquist twice.
    half = np.abs(spectrum[: n // 2 + 1]) ** 2
    doubled = half.copy()
    doubled[1 : (n + 1) // 2] *= 2
    bound = _bound(n, math.sqrt(float(np.sum(doubled))) / math.sqrt(n))
    error = float(np.max(np.abs(actual - expected)))
    return error / bound if bound else error


def live_frames(stream: ReplayStream) -> dict[str, list[np.ndarray]]:
    """Each call site's input frames: windowed as the call site windows them."""
    frames: dict[str, list[np.ndarray]] = {"pitch": [], "quality": [], "sibilant": []}
    for windows in analyzer_windows(stream, DURATIONS):
        pitch = windows[PITCH_WINDOW_S].astype(np.float64)
        quality = windows[QUALITY_WINDOW_S].astype(np.float64)
        sibilant = windows[SIBILANT_FRAME_S].astype(np.float64)
        if len(pitch) >= 3:
            frames["pitch"].append((pitch - np.mean(pitch)) * np.hanning(len(pitch)))
        if len(quality) >= 3:
            frames["quality"].append((quality - np.mean(quality)) * np.hanning(len(quality)))
        frames["sibilant"].append(sibilant * np.hamming(len(sibilant)))
    return frames


def _rated_streams() -> list[ReplayStream]:
    """Every replay stream at its microphone rate, plus each 20 ms stream at 16 kHz."""
    return [*replay_streams(), *(decimated(stream) for stream in twenty_ms_streams())]


RATED = _rated_streams()


@pytest.mark.parametrize("stream", RATED, ids=[stream.name for stream in RATED])
def test_rfft_matches_numpy_on_every_live_frame_length(stream: ReplayStream) -> None:
    """Every distinct frame length, full and warming up, at each call site."""
    for site, frames in live_frames(stream).items():
        full_length = FULL_LENGTHS[stream.sample_rate_hz][site]
        warming_up = {len(frame): frame for frame in frames if len(frame) < full_length}
        full = [frame for frame in frames if len(frame) == full_length][::10]
        assert full
        for frame in [*warming_up.values(), *full]:
            assert rfft_error_ratio(frame, len(frame)) <= 1.0
            if site in ("pitch", "quality"):
                # _autocorrelate_nonnegative: zero-padded rfft, then irfft of the power.
                size = 1 << (2 * len(frame) - 1).bit_length()
                assert rfft_error_ratio(frame, size) <= 1.0
                spectrum = np.fft.rfft(frame, n=size)
                assert irfft_error_ratio(spectrum * np.conjugate(spectrum), size) <= 1.0


@pytest.mark.parametrize("rate", sorted(FULL_LENGTHS))
def test_full_lengths_and_autocorrelation_sizes_are_the_listed_ones(rate: int) -> None:
    stream = next(s for s in RATED if s.sample_rate_hz == rate)
    windows = list(analyzer_windows(stream, DURATIONS))[-1]
    lengths = {
        "pitch": len(windows[PITCH_WINDOW_S]),
        "quality": len(windows[QUALITY_WINDOW_S]),
        "sibilant": len(windows[SIBILANT_FRAME_S]),
    }
    assert lengths == FULL_LENGTHS[rate]
    sizes = tuple(1 << (2 * lengths[site] - 1).bit_length() for site in ("pitch", "quality"))
    assert sizes == AUTOCORRELATION_SIZES[rate]


@pytest.mark.parametrize("n", [1, 2, 3, 4, 5, 6, 7, 8, 9, 15, 16, 17, 31, 32, 33, 100])
def test_short_and_odd_lengths_match_numpy(n: int) -> None:
    frame = replay_streams()[0].samples[1000 : 1000 + n].astype(np.float64)
    assert rfft_error_ratio(frame, n) <= 1.0
    spectrum = np.fft.rfft(frame, n=n)
    assert irfft_error_ratio(spectrum, n) <= 1.0
    # irfft with an odd n reads the last bin's imaginary part; with an even n, it does not.
    assert irfft_error_ratio(spectrum + 0.25j, n) <= 1.0


def test_irfft_pads_and_cuts_the_spectrum_like_numpy() -> None:
    spectrum = np.fft.rfft(replay_streams()[0].samples[:64].astype(np.float64))
    for n in (16, 64, 100, 127):
        assert irfft_error_ratio(spectrum, n) <= 1.0
    # Without n, both take n = 2 * (bins - 1).
    assert len(vocal_analyzer_core.irfft(spectrum)) == len(np.fft.irfft(spectrum)) == 64


def test_a_zero_length_raises_numpy_s_error() -> None:
    message = r"Invalid number of FFT data points \(0\) specified."
    with pytest.raises(ValueError, match=message):
        np.fft.rfft([1.0], n=0)
    with pytest.raises(ValueError, match=message):
        vocal_analyzer_core.rfft([1.0], n=0)
