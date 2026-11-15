"""The Rust rfft and irfft reproduce np.fft (pocketfft) to rounding at every live length.

NumPy's pocketfft factors a length into radices 2 to 7 and larger primes with a
real-input algorithm, or runs its own Bluestein transform where a large prime factor
makes that cheaper; the port runs a complex radix-2 transform for powers of two and
Bluestein's chirp convolution (three radix-2 transforms of the power of two M >= 2n - 1)
for every other length. The orders differ, so the outputs differ by rounding. Each
output's tolerance is

    (E_rust(n) + E_pocketfft(n)) * ||y||_2,

with ||y||_2 the exact output's norm (sqrt(n) * ||x||_2 for rfft by Parseval,
||X||_2 / sqrt(n) for irfft of the full Hermitian spectrum X), u = 2**-53 and
gamma_k = k*u / (1 - k*u). Products of two error terms are dropped: each is below 1e-12
here.

Twiddles. Higham (Accuracy and Stability of Numerical Algorithms, 2nd ed., Thm 24.2):
a radix-2 transform of length M whose twiddles satisfy |w_hat - w| <= mu errs by at most
H(M, mu) * ||y||_2, H = L*eta / (1 - L*eta), L = log2(M), eta = mu + gamma_4*(sqrt(2) + mu).
exp(i*fl(theta)) is off by at most |fl(theta) - theta|, and cos and sin each round to
under one ulp (the libm crate's and the platform libm's accuracy), at most u for a value
of modulus at most 1, so sqrt(2)*u together. fl(pi) = pi*(1 + e_pi) with
|e_pi| = 0.351u, and each rounding of the angle adds a relative u:

- fft.rs radix-2: theta = 2*PI*k/n < pi, one rounding (2 * and / n are exact for a
  power of two): mu_r = pi*(e_pi + u) + sqrt(2)*u = 5.66u.
- fft.rs Bluestein chirp: theta = PI*(k^2 mod 2n)/n < 2*pi, two roundings:
  mu_c = 2*pi*(e_pi + 2u) + sqrt(2)*u = 16.19u.
- pocketfft (sincos_2pibyn in the pocketfft_hdronly.h that NumPy 2.4.4 vendors): each
  twiddle is the complex product of two table entries, each the cos and sin of an angle
  folded into the first octant, fl(fl(pi/4/n) * x) <= pi/4 (two roundings); the product
  adds sqrt(2)*gamma_2: mu_p = 2*(pi/4*(e_pi + 2u) + sqrt(2)*u) + sqrt(2)*gamma_2 = 9.35u.

Measured against 30-digit values: fft.rs's radix-2 twiddles reach 3.37u (every k at
every n = 2..16384, both signs; largest at n = 16384, k = 6001) and its chirps 12.22u
(every k at every non-power-of-two n = 3..5760; largest at n = 5285, k = 2875).
pocketfft's table, built from that header with Apple clang with and without FMA
contraction, reaches 2.59u on 29 lengths (the powers of two to 16384, the nine full
lengths and six others).

Rust side. A power of two: E_rust = H(n, mu_r). Any other n, per output, with
t = H(M, mu_r), s = sqrt((2n - 1)/n) and e1 = mu_c + sqrt(2)*gamma_2*(1 + mu_c), the
error of one chirp multiplication:

    E_rust = (1 + s)*e1 + s*mu_c + 2*s*t + s*rho*(sqrt(2)*gamma_2 + t)   [+ 2u for irfft]

The kernel b, the conjugate chirp on the circular indices -(n - 1)..n - 1, has
||b||_2 = sqrt(2n - 1) = s*sqrt(n), so by Cauchy-Schwarz an error vector d in the signal
a = x*w reaches output k as |(d (*) b)_k| <= ||d||_2 * sqrt(2n - 1). That gives s*e1 for
the pre-multiplication and s*t for the transform of a (its error, mapped back by the
exact inverse, has norm t*||a||_2), and, with a and b swapped, s*mu_c for the kernel's
own error and s*t for its transform. The pointwise product's rounding and the inverse
transform act on C = A . B, with ||C||_2 <= max|B| * ||A||_2 = rho*s*sqrt(M)*||y||_2,
which gives s*rho*(sqrt(2)*gamma_2 + t); rho = max|B| / rms(B) is the flatness of the
kernel's spectrum B (rms(B) = ||b||_2). The post-multiplication adds e1*|y_k|, the 1/M
scale is exact and irfft's 1/n adds 2u. kernel_flatness computes rho for each n: at
every non-power-of-two n = 3..5760 it lies between 1.42 and 1.82 (n = 5), and between
1.48 and 1.52 at the nine full lengths.

pocketfft side, assumed: E_pocketfft = H(M, mu_p) with the Rust side's M (n for a power
of two), plus 2u for irfft at other n (NumPy scales by fl(1/n)). Higham's theorem covers
radix 2; pocketfft's radix-3, 5, 7 and generic passes and its Bluestein path are assumed
to stay within it. Against an exactly summed DFT (math.fsum of the products'
double-double parts) on nine frames of a 220 Hz sine (n = 1009, 1102, 1280, 4999, 5292,
5760; 4096 and 16384 zero-padded; irfft of a 4096-bin power spectrum), pocketfft's
largest error is 0.58% of E_pocketfft * ||y||_2 (n = 1009, a Bluestein length in
pocketfft) and fft.rs's 0.93% of E_rust * ||y||_2 (n = 16384).

Per log2(M), the tolerance is 26.32u for powers of two (11.32u Rust, 15.01u pocketfft)
and between 76.5u and 78.5u at the nine full Bluestein lengths (91.4u at n = 5).

Measured on macOS arm64 (NumPy 2.4.4) over the 4,650 live transforms below (every
warming-up length and every tenth full-length frame of each call site, on all 40 replay
streams and the 10 decimated 16 kHz streams), the largest error is 0.52% of its bound
for Bluestein lengths, 0.62% for the zero-padded powers of two and 0.32% for irfft. On
every fifth stream, 86% of rfft bins and 73% of irfft outputs differ in their last bits.
The DC bin and an even n's Nyquist bin have exactly zero imaginary parts in both.
"""

from __future__ import annotations

import functools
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
SQRT2 = math.sqrt(2.0)
# |pi - fl(pi)| / pi, about 0.351u: sin(fl(pi)) is pi - fl(pi) to 1e-48.
PI_RELATIVE_ERROR = math.sin(math.pi) / math.pi


def gamma(k: int) -> float:
    return k * UNIT_ROUNDOFF / (1 - k * UNIT_ROUNDOFF)


# Twiddle accuracy |w_hat - w| <= mu, derived in the module docstring.
MU_RADIX2 = math.pi * (PI_RELATIVE_ERROR + UNIT_ROUNDOFF) + SQRT2 * UNIT_ROUNDOFF
MU_CHIRP = 2 * math.pi * (PI_RELATIVE_ERROR + 2 * UNIT_ROUNDOFF) + SQRT2 * UNIT_ROUNDOFF
MU_POCKETFFT = 2 * (
    math.pi / 4 * (PI_RELATIVE_ERROR + 2 * UNIT_ROUNDOFF) + SQRT2 * UNIT_ROUNDOFF
) + SQRT2 * gamma(2)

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


def _higham(m: int, mu: float) -> float:
    """Thm 24.2's relative normwise error of a radix-2 transform of length m."""
    eta = mu + gamma(4) * (SQRT2 + mu)
    stages = max(math.log2(m), 1.0)
    return stages * eta / (1 - stages * eta)


@functools.cache
def kernel_flatness(n: int) -> float:
    """max|B| / rms(B) for B the length-M transform of Bluestein's kernel at length n."""
    m = _transform_length(n)
    k = np.arange(n, dtype=np.int64)
    chirp = np.exp(-1j * np.pi * ((k * k) % (2 * n)) / n)
    kernel = np.zeros(m, dtype=np.complex128)
    kernel[:n] = np.conjugate(chirp)
    kernel[m - n + 1 :] = np.conjugate(chirp[1:])[::-1]
    spectrum = np.abs(np.fft.fft(kernel))
    return float(np.max(spectrum) / math.sqrt(float(np.mean(spectrum**2))))


def rust_relative_error(n: int, *, inverse: bool = False) -> float:
    """The Rust transform's error over ||y||_2: normwise for a power of two, else per output."""
    m = _transform_length(n)
    if m == n:
        return _higham(n, MU_RADIX2)
    transform = _higham(m, MU_RADIX2)
    spread = math.sqrt((2 * n - 1) / n)
    chirp_product = MU_CHIRP + SQRT2 * gamma(2) * (1 + MU_CHIRP)
    product = SQRT2 * gamma(2) + transform
    scale = 2 * UNIT_ROUNDOFF if inverse else 0.0
    return (
        (1 + spread) * chirp_product
        + spread * MU_CHIRP
        + 2 * spread * transform
        + spread * kernel_flatness(n) * product
        + scale
    )


def pocketfft_relative_error(n: int, *, inverse: bool = False) -> float:
    """np.fft's assumed error over ||y||_2: one radix-2-like transform of Rust's length."""
    m = _transform_length(n)
    scale = 2 * UNIT_ROUNDOFF if inverse and m != n else 0.0
    return _higham(m, MU_POCKETFFT) + scale


def fft_difference_bound(n: int, output_norm: float, *, inverse: bool = False) -> float:
    """Bound on |Rust - np.fft| at each output of a length-n rfft (irfft if inverse).

    For a power of two it bounds the whole difference's 2-norm too. output_norm is the
    exact output's 2-norm.
    """
    relative = rust_relative_error(n, inverse=inverse)
    return (relative + pocketfft_relative_error(n, inverse=inverse)) * output_norm


def rfft_error_ratio(frame: np.ndarray, n: int) -> float:
    """The largest bin error over its bound; also checks dtype, shape and real bins."""
    expected = np.fft.rfft(frame, n=n)
    actual = vocal_analyzer_core.rfft(frame, n=n)
    assert actual.dtype == np.complex128 and actual.shape == expected.shape
    assert actual[0].imag == 0.0 and (n % 2 or actual[-1].imag == 0.0)
    padded = np.zeros(n)
    padded[: min(n, len(frame))] = frame[:n]
    bound = fft_difference_bound(n, math.sqrt(n) * float(np.linalg.norm(padded)))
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
    norm = math.sqrt(float(np.sum(doubled))) / math.sqrt(n)
    bound = fft_difference_bound(n, norm, inverse=True)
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
