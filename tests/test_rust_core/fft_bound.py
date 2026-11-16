"""The bound on the difference between the Rust FFT and np.fft (pocketfft), per output.

NumPy's pocketfft factors a length into radices 2 to 7 and larger primes with a
real-input algorithm, or runs its own Bluestein transform where a large prime factor
makes that cheaper. The port (``rust/crates/vocal-core/src/fft/``) runs a mixed-radix
Stockham transform (radix 4, 2, 3, 5 and a generic pass for the primes 7 to 31), on
``n / 2`` points plus a split step for an even ``n`` whose half has no prime factor above
31, on all ``n`` points otherwise, and Bluestein's chirp convolution (three Stockham
transforms of the power of two M >= 2n - 1) for a length with a larger prime factor. The
orders differ, so the outputs differ by rounding. Each output's tolerance is

    (E_rust(n) + E_pocketfft(n)) * ||y||_2,

with ||y||_2 the exact output's norm (sqrt(n) * ||x||_2 for rfft by Parseval,
||X||_2 / sqrt(n) for irfft of the full Hermitian spectrum X), u = 2**-53 and
gamma_k = k*u / (1 - k*u).

Both sides' bounds model each rounding as relative, |delta| <= u, which holds while every
operation's exact result is zero or a finite normal float64 (magnitude at least 2**-1022).
With subnormal values the error has an absolute part as well: rfft at n = 6 of
x = [0, 2**-1074, 0, 0, 0, 0] is correctly rounded at bin 1 and still differs from the
exact value by 2.6e-324, where E_rust * ||y||_2 is 1.7e-338.

Twiddles. Every twiddle, chirp and generic-pass constant is ``plan::root``:
exp(-2 pi i t / N) from cos and sin of pi/4 * (r / N) <= pi/4, with the octant and
r < N exact in integers. fl(pi/4) = (pi/4)(1 + e_pi), |e_pi| = 0.351u, and the division
and the product each round by a relative u, so the angle errs by at most
(pi/4)((1 + e_pi)(1 + u)**2 - 1); cos and sin each round to under one ulp (the libm
crate's accuracy), at most u for a value of modulus at most 1, so sqrt(2)*u together:
mu = 3.26u. Measured against cos and sin of the exact angle in double-double: 1.98u at
most, over every t < N for every N = 2..16384 (largest at N = 12393, t = 1574), and 1.65u
over N = 23040, 32768, 44100, 46080, 65536, 88200 and 192000. Radix 3 and 5 use the
nearest doubles to sqrt(3)/2 and the cosines and sines of 2pi/5 and 4pi/5, each within
u/2. A product with a twiddle errs by tau = mu + (1 + mu) sqrt(2) gamma_2 relative to
the product (Higham, Accuracy and Stability of Numerical Algorithms, 2nd ed., Lemma 3.5).

Stockham transform (Higham's framework, Sec. 24.1). A pass of radix p applies, per group
of p points, the p-point transform F_p, whose norm is sqrt(p) with F_p / sqrt(p) unitary,
then multiplies by twiddles (the last pass by none), then permutes. A computed pass
differs from the exact one applied to its computed input by at most
e_s * sqrt(p) * ||input||_2, with e_s = (1 + b_p)(1 + tau) - 1 (b_p for the last pass), so
the transform's relative normwise error is C(n) = prod_s (1 + e_s) - 1, which also bounds
each output over ||y||_2. b_p, the p-point transform's own relative error, comes from its
operations as ``stockham.rs`` orders them (``_butterfly_error``): each rounding is
delta * (exact value), |delta| <= u, and each constant's error is (k_hat - k) * (its
input), carried linearly to the outputs. With A[i, j] = |source j's coefficient in output
component i| * its |delta| bound and V the sources' exact values as rows over the 2p
real inputs, the error is at most min(||A||_2 ||V||_2, ||A |V| ||_2) * ||x||_2. Terms of
second order in u are covered by a factor 1 + 1e-6. b_2 = 1.00u, b_4 = 2.74u,
b_3 = 4.64u, b_5 = 9.33u, b_7 = 26.3u, b_19 = 67.7u, b_29 = 105.6u and b_31 = 113.5u;
tau = 6.09u.

Split step (``real.rs``), even n = 2m. Z, the m-point transform of x_2j + i x_2j+1,
errs by C(m) ||Z||_2 = C(m) ||y||_2 / sqrt(2), and the map from Z to the full spectrum is
sqrt(2) times an isometry, so that error reaches the bins as C(m) ||y||_2. The split's own
roundings on the computed Z give at bin k at most a |E_k| + b |O_k|, with E and O the
transforms of the even and odd samples, a = 2u + u**2, b' = u + mu(1 + u) +
sqrt(2) gamma_2 (1 + mu)(1 + u) and b = b' + u(1 + b'); each k reaches at most two bins
(X_k and conj X_(k+m)) and ||E||**2 + ||O||**2 = ||y||**2 / 2, so the bins' error norm is
at most S = sqrt(a**2 + b**2) = 8.33u relative to ||y||_2: E_rust = (1 + C(m))(1 + S) - 1.
irfft runs the same steps backwards on 2Z from the exact bins with the same a and b,
then scales by 1/n (exact for a power of two, else (1 + u)**2 - 1 for fl(1/n) and the
product): E_rust = (1 + S)(1 + C(m))(1 + s_n) - 1.

Full complex transform (odd n, or a half with a prime factor above 31): rfft has
E_rust = C(n) with C(n) from the Stockham passes or Bluestein; irfft multiplies by
(1 + s_n). Bluestein, per output, with t = C(M), s = sqrt((2n - 1)/n) and
e1 = mu + sqrt(2)*gamma_2*(1 + mu), the error of one chirp multiplication:

    C(n) = (1 + s)*e1 + s*mu + 2*s*t + s*rho*(sqrt(2)*gamma_2 + t)

The kernel b, the conjugate chirp on the circular indices -(n - 1)..n - 1, has
||b||_2 = sqrt(2n - 1) = s*sqrt(n), so by Cauchy-Schwarz an error vector d in the signal
a = x*w reaches output k as |(d (*) b)_k| <= ||d||_2 * sqrt(2n - 1). That gives s*e1 for
the pre-multiplication and s*t for the transform of a, and, with a and b swapped, s*mu
for the kernel's own error and s*t for its transform. The pointwise product's rounding
and the inverse transform act on C = A . B, with ||C||_2 <= max|B| * ||A||_2 =
rho*s*sqrt(M)*||y||_2, which gives s*rho*(sqrt(2)*gamma_2 + t); rho = max|B| / rms(B) is
the flatness of the kernel's spectrum B (rms(B) = ||b||_2). The post-multiplication adds
e1*|y_k|, and the 1/M scale is exact. kernel_flatness computes rho for each n: at every
non-power-of-two n = 3..5760 it lies between 1.42 and 1.82 (n = 5).

pocketfft side, assumed: E_pocketfft = H(M, mu_p) with M = n for a power of two and the
power of two M >= 2n - 1 otherwise, plus 2u for irfft at other n (NumPy scales by
fl(1/n)). Higham's Thm 24.2: a radix-2 transform of length M whose twiddles satisfy
|w_hat - w| <= mu errs by at most H(M, mu) * ||y||_2, H = L*eta / (1 - L*eta),
L = log2(M), eta = mu + gamma_4*(sqrt(2) + mu). pocketfft's twiddle is the complex product
of two table entries (sincos_2pibyn in the pocketfft_hdronly.h that NumPy 2.4.4 vendors),
each the cos and sin of an angle folded into the first octant, fl(fl(pi/4/n) * x) <= pi/4:
mu_p = 2*(pi/4*(e_pi + 2u) + sqrt(2)*u) + sqrt(2)*gamma_2 = 9.35u (measured 2.59u on 29
lengths). Higham's theorem covers radix 2; pocketfft's radix-3, 5, 7 and generic passes
and its Bluestein path are assumed to stay within it. Against an exactly summed DFT on
nine frames of a 220 Hz sine, its largest error was 0.58% of E_pocketfft * ||y||_2.

Against an exactly summed DFT (math.fsum of the products' double-double parts, with
double-double twiddles) on 26 frames, Hann-windowed 220 Hz sines and noise from the
replay set and power spectra for irfft, at every live length of both rates and at
n = 400, 1009, 1280, 2018, 2205, 4096 and 4999, the Rust transform's largest error is
1.3% of E_rust * ||y||_2 (n = 1024 rfft); the largest normwise error is 2.5u (n = 1009).

E_rust is below the radix-2 and Bluestein bound this module derived before (at
b75ce298d) at every length from 1 to 23040, rfft and irfft (largest ratio 0.74, at
n = 2). At the live lengths it is 4.2u to 18.6u per log2(n) (44.6u at n = 1024, 187.7u at
1102), against 11.3u per log2(n) for powers of two and 61.5u to 63.5u per log2 M for
Bluestein before.
"""

from __future__ import annotations

import functools
import math

import numpy as np

UNIT_ROUNDOFF = 2.0**-53
# The Hamming window's weights differ by at most 2**-51 between the port (libm's cos) and
# NumPy (the platform's cos), each within one ulp of the true cosine; with the product's
# rounding on each side a windowed sample differs by < 2**-50 * |sample|.
WINDOWED_SAMPLE = 2.0**-50
SQRT2 = math.sqrt(2.0)
# |pi - fl(pi)| / pi, about 0.351u: sin(fl(pi)) is pi - fl(pi) to 1e-48.
PI_RELATIVE_ERROR = math.sin(math.pi) / math.pi
SECOND_ORDER = 1 + 1e-6


def gamma(k: int) -> float:
    return k * UNIT_ROUNDOFF / (1 - k * UNIT_ROUNDOFF)


U = UNIT_ROUNDOFF
# Twiddle accuracy |w_hat - w| <= mu, derived in the module docstring.


def compose(*errors: float) -> float:
    """prod(1 + e) - 1, without rounding 1 + e."""
    return math.expm1(sum(math.log1p(e) for e in errors))


# (1 + e_pi)(1 + u)**2 - 1 written out: 1 + u rounds to 1 in floating point, and the
# second-order terms are covered by SECOND_ORDER.
MU_ROOT = SECOND_ORDER * (math.pi / 4 * (PI_RELATIVE_ERROR + 2 * U) + SQRT2 * U)
MU_POCKETFFT = 2 * (math.pi / 4 * (PI_RELATIVE_ERROR + 2 * U) + SQRT2 * U) + SQRT2 * gamma(2)
TWIDDLE_PRODUCT = SECOND_ORDER * (MU_ROOT + SQRT2 * gamma(2))
# fl(1/n) and the product, for a length that is not a power of two.
INVERSE_SCALE = SECOND_ORDER * 2 * U
# The radices stockham.rs has passes for; plan.rs PRIMES.
PRIMES = (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31)
_SPLIT_B1 = U + MU_ROOT + SQRT2 * gamma(2)
SPLIT = SECOND_ORDER * math.hypot(2 * U, _SPLIT_B1 + U)


def stockham_radices(n: int) -> list[int] | None:
    """plan.rs ``radices``: 4 while 4 divides, then the primes; None past 31."""
    radices = []
    while n % 4 == 0:
        radices.append(4)
        n //= 4
    for prime in PRIMES:
        while n % prime == 0:
            radices.append(prime)
            n //= prime
    return radices if n == 1 else None


class _Value:
    """A real intermediate of a p-point transform: its exact value as coefficients over the
    2p real inputs, and its error as signed coefficients over the error sources."""

    def __init__(self, exact: np.ndarray, error: dict[int, float]) -> None:
        self.exact = exact
        self.error = error


class _Butterfly:
    """Replays a p-point transform's operations, recording each error source's |delta|
    bound and the exact value it multiplies."""

    def __init__(self, p: int) -> None:
        self.p = p
        self.weights: list[float] = []
        self.values: list[np.ndarray] = []

    def input(self, index: int) -> tuple[_Value, _Value]:
        parts = []
        for part in (0, 1):
            exact = np.zeros(2 * self.p)
            exact[2 * index + part] = 1.0
            parts.append(_Value(exact, {}))
        return parts[0], parts[1]

    def _source(self, weight: float, value: np.ndarray) -> int:
        self.weights.append(weight)
        self.values.append(value)
        return len(self.weights) - 1

    @staticmethod
    def _combine(a: dict[int, float], b: dict[int, float], sign: float) -> dict[int, float]:
        out = dict(a)
        for key, coefficient in b.items():
            out[key] = out.get(key, 0.0) + sign * coefficient
        return out

    def add(self, a: _Value | None, b: _Value, sign: float = 1.0) -> _Value:
        if a is None:  # 0 + b, exact
            return _Value(sign * b.exact, {k: sign * c for k, c in b.error.items()})
        exact = a.exact + sign * b.exact
        error = self._combine(a.error, b.error, sign)
        error[self._source(U, exact)] = 1.0
        return _Value(exact, error)

    def scale(self, a: _Value, constant: float, constant_error: float | None) -> _Value:
        """a times a double within constant_error of ``constant``, or by a power of two
        (``None``), which is exact."""
        exact = constant * a.exact
        error = {k: constant * c for k, c in a.error.items()}
        if constant_error is not None:
            error[self._source(constant_error, a.exact)] = 1.0
            error[self._source(U * (1 + constant_error / abs(constant)), exact)] = 1.0
        return _Value(exact, error)

    def bound(self, outputs: list[_Value]) -> float:
        """The relative normwise error: the error bound over ||F_p x|| = sqrt(p) ||x||."""
        a = np.zeros((len(outputs), len(self.weights)))
        for row, output in enumerate(outputs):
            for key, coefficient in output.error.items():
                a[row, key] = abs(coefficient) * self.weights[key]
        v = np.array(self.values)
        bound = min(np.linalg.norm(a, 2) * np.linalg.norm(v, 2), np.linalg.norm(a @ np.abs(v), 2))
        return SECOND_ORDER * float(bound) / math.sqrt(self.p)


Complex = tuple[_Value, _Value]


def _cadd(f: _Butterfly, a: Complex, b: Complex, sign: float = 1.0) -> Complex:
    return f.add(a[0], b[0], sign), f.add(a[1], b[1], sign)


def _cscale(f: _Butterfly, a: Complex, constant: float, error: float | None) -> Complex:
    return f.scale(a[0], constant, error), f.scale(a[1], constant, error)


def _minus_i(f: _Butterfly, a: Complex) -> Complex:
    return a[1], f.scale(a[0], -1.0, None)


# Nearest doubles to irrational constants are within u/2 (checked against 40-digit values).
_NEAREST = U / 2


def _transform(f: _Butterfly) -> list[Complex]:
    """The p-point transform's outputs, in stockham.rs's operation order."""
    p = f.p
    a = [f.input(j) for j in range(p)]
    if p == 2:
        return [_cadd(f, a[0], a[1]), _cadd(f, a[0], a[1], -1.0)]
    if p == 4:
        even_sum, even_difference = _cadd(f, a[0], a[2]), _cadd(f, a[0], a[2], -1.0)
        odd_sum, odd_difference = _cadd(f, a[1], a[3]), _minus_i(f, _cadd(f, a[1], a[3], -1.0))
        return [
            _cadd(f, even_sum, odd_sum),
            _cadd(f, even_difference, odd_difference),
            _cadd(f, even_sum, odd_sum, -1.0),
            _cadd(f, even_difference, odd_difference, -1.0),
        ]
    if p == 3:
        total = _cadd(f, a[1], a[2])
        middle = _cadd(f, a[0], _cscale(f, total, 0.5, None), -1.0)
        turned = _cscale(f, _minus_i(f, _cadd(f, a[1], a[2], -1.0)), math.sqrt(3) / 2, _NEAREST)
        return [_cadd(f, a[0], total), _cadd(f, middle, turned), _cadd(f, middle, turned, -1.0)]
    if p == 5:
        c1, c2 = math.cos(2 * math.pi / 5), math.cos(4 * math.pi / 5)
        s1, s2 = math.sin(2 * math.pi / 5), math.sin(4 * math.pi / 5)
        sum1, sum2 = _cadd(f, a[1], a[4]), _cadd(f, a[2], a[3])
        d1, d2 = _cadd(f, a[1], a[4], -1.0), _cadd(f, a[2], a[3], -1.0)
        real1 = _cadd(
            f, _cadd(f, a[0], _cscale(f, sum1, c1, _NEAREST)), _cscale(f, sum2, c2, _NEAREST)
        )
        real2 = _cadd(
            f, _cadd(f, a[0], _cscale(f, sum1, c2, _NEAREST)), _cscale(f, sum2, c1, _NEAREST)
        )
        turned1 = _minus_i(f, _cadd(f, _cscale(f, d1, s1, _NEAREST), _cscale(f, d2, s2, _NEAREST)))
        turned2 = _minus_i(
            f, _cadd(f, _cscale(f, d1, s2, _NEAREST), _cscale(f, d2, s1, _NEAREST), -1.0)
        )
        return [
            _cadd(f, _cadd(f, a[0], sum1), sum2),
            _cadd(f, real1, turned1),
            _cadd(f, real2, turned2),
            _cadd(f, real2, turned2, -1.0),
            _cadd(f, real1, turned1, -1.0),
        ]
    half = (p - 1) // 2
    sums = [_cadd(f, a[j], a[p - j]) for j in range(1, half + 1)]
    differences = [_cadd(f, a[j], a[p - j], -1.0) for j in range(1, half + 1)]
    total = a[0]
    for value in sums:
        total = _cadd(f, total, value)
    outputs: list[Complex | None] = [None] * p
    outputs[0] = total
    for r in range(1, half + 1):
        real = a[0]
        imaginary: Complex | None = None
        for j in range(1, half + 1):
            angle = 2 * math.pi * ((j * r) % p) / p
            real = _cadd(f, real, _cscale(f, sums[j - 1], math.cos(angle), MU_ROOT))
            term = _cscale(f, differences[j - 1], math.sin(angle), MU_ROOT)
            imaginary = term if imaginary is None else _cadd(f, imaginary, term)
        assert imaginary is not None
        turned = _minus_i(f, imaginary)
        outputs[r] = _cadd(f, real, turned)
        outputs[p - r] = _cadd(f, real, turned, -1.0)
    return [value for value in outputs if value is not None]


@functools.cache
def butterfly_error(p: int) -> float:
    """b_p: the p-point transform's relative normwise error, from its operations."""
    f = _Butterfly(p)
    return f.bound([part for output in _transform(f) for part in output])


@functools.cache
def stockham_relative_error(n: int) -> float:
    """C(n) for a length the Stockham passes handle."""
    radices = stockham_radices(n)
    assert radices is not None, n
    errors = [butterfly_error(radix) for radix in radices]
    return compose(*errors, *[TWIDDLE_PRODUCT] * (len(radices) - 1))


def bluestein_length(n: int) -> int:
    """The power of two M >= 2n - 1 Bluestein convolves at (n itself for a power of two)."""
    return n if n & (n - 1) == 0 else 1 << (2 * n - 1).bit_length()


@functools.cache
def kernel_flatness(n: int) -> float:
    """max|B| / rms(B) for B the length-M transform of Bluestein's kernel at length n."""
    m = bluestein_length(n)
    k = np.arange(n, dtype=np.int64)
    chirp = np.exp(-1j * np.pi * ((k * k) % (2 * n)) / n)
    kernel = np.zeros(m, dtype=np.complex128)
    kernel[:n] = np.conjugate(chirp)
    kernel[m - n + 1 :] = np.conjugate(chirp[1:])[::-1]
    spectrum = np.abs(np.fft.fft(kernel))
    return float(np.max(spectrum) / math.sqrt(float(np.mean(spectrum**2))))


@functools.cache
def complex_relative_error(n: int) -> float:
    """C(n): normwise through the Stockham passes, per output through Bluestein."""
    if stockham_radices(n) is not None:
        return stockham_relative_error(n)
    transform = stockham_relative_error(bluestein_length(n))
    spread = math.sqrt((2 * n - 1) / n)
    chirp_product = MU_ROOT + SQRT2 * gamma(2) * (1 + MU_ROOT)
    return (
        (1 + spread) * chirp_product
        + spread * MU_ROOT
        + 2 * spread * transform
        + spread * kernel_flatness(n) * (SQRT2 * gamma(2) + transform)
    )


def splits(n: int) -> bool:
    """real.rs ``splits``: even n whose half the Stockham passes handle."""
    return n % 2 == 0 and stockham_radices(n // 2) is not None


def rust_relative_error(n: int, *, inverse: bool = False) -> float:
    """The Rust transform's error over ||y||_2 at each output."""
    scale = INVERSE_SCALE if inverse and n & (n - 1) else 0.0
    if splits(n):
        return compose(complex_relative_error(n // 2), SPLIT, scale)
    return compose(complex_relative_error(n), scale)


def _higham(m: int, mu: float) -> float:
    """Thm 24.2's relative normwise error of a radix-2 transform of length m."""
    eta = mu + gamma(4) * (SQRT2 + mu)
    stages = max(math.log2(m), 1.0)
    return stages * eta / (1 - stages * eta)


def pocketfft_relative_error(n: int, *, inverse: bool = False) -> float:
    """np.fft's assumed error over ||y||_2: one radix-2-like transform of length M."""
    m = bluestein_length(n)
    scale = 2 * UNIT_ROUNDOFF if inverse and m != n else 0.0
    return _higham(m, MU_POCKETFFT) + scale


def fft_difference_bound(n: int, output_norm: float, *, inverse: bool = False) -> float:
    """Bound on |Rust - np.fft| at each output of a length-n rfft (irfft if inverse).

    output_norm is the exact output's 2-norm.
    """
    relative = rust_relative_error(n, inverse=inverse)
    return (relative + pocketfft_relative_error(n, inverse=inverse)) * output_norm
