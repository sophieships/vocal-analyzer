"""Scoring, physical plausibility and ranking for Burg formant candidates."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import parselmouth

# Cost added per NaN frame in ``_score_formant_track``, in the same
# dimensionless units as the median-normalized roughness term. 4.0 is the
# normalized cost of one frame-to-frame jump of twice the track median
# ((2.0)**2); equivalently, a transient spike to ~2.4x the median (a spike to
# k*median costs ~2*(k-1)**2 for the jump up plus the jump back down, and
# 2*(k-1)**2 = 4 at k ~ 2.4). One undefined frame is "worth" that much
# roughness. This keeps the pre-#432 semantics — NaNs trade off against
# roughness instead of dominating selection lexicographically (the old 1e6
# raw-Hz penalty equalled a 1000 Hz jump, comparable to real track roughness;
# 1e6 in normalized units would not be) — and it preserves the #421 guarantee:
# a ceiling that emits a spurious finite spike beyond ~2.4x the median accrues
# MORE cost than a ceiling that honestly leaves the same frame undefined
# (a #421-scale 14 kHz spike against a ~2.8 kHz median costs ~32 vs 4).
FORMANT_TRACK_NAN_PENALTY = 4.0

# Plausibility floor for a corridor candidate's F1-F3 track medians (Hz). A
# candidate outside these bounds is acoustically impossible for a human vocal
# tract and is excluded from ranking. The bands are deliberately wide: they
# screen out impossible tracks, not atypical voices, so children and high-F0
# sopranos stay inside them. Do not narrow them to adult-typical ranges; that
# would bias the search against high voices. Ordering (F1 < F2 < F3) and the
# minimum spacings are what reject a tracker that lost F2 and locked onto the
# next resonance (#476: F2 2640 Hz with F3 - F2 ~ 228 Hz), and the
# at-most-ceiling check rejects a whole-track out-of-band median (#421).
PLAUSIBLE_F1_RANGE_HZ = (150.0, 1200.0)
PLAUSIBLE_F2_RANGE_HZ = (400.0, 4500.0)
PLAUSIBLE_F3_RANGE_HZ = (1400.0, 5500.0)
PLAUSIBLE_MIN_F2_F1_SPACING_HZ = 150.0
PLAUSIBLE_MIN_F3_F2_SPACING_HZ = 300.0
# Identity-continuity cost. The consensus is the median of each formant's
# track median across the plausible coarse candidates. A candidate's cost is
# ``FORMANT_IDENTITY_WEIGHT * sum_k excess_k ** 2`` over F1-F3, where
# ``excess_k = max(0, |ln(median_k / consensus_k)| - ln(FORMANT_IDENTITY_TOLERANCE_RATIO))``.
# It penalizes a ceiling whose tracker put a different resonance in a formant
# slot than the other ceilings did.
#
# The tolerance makes ordinary ceiling-dependent shifts cost nothing. Raising
# the ceiling can move a formant estimate by 15-25 % on a steady vowel
# (KlattGrid /a/ F1 ~800 Hz at 4500-4750 Hz, 930-1020 Hz at 5500 Hz). On such
# vowels every ceiling's roughness is near zero, so an identity cost without a
# tolerance decided the search alone and pulled it to the middle of the grid;
# the #487 campaign measured that as KlattGrid summed |error| 595 -> 1600 Hz.
# A different resonance in the slot is a much larger ratio: #476's lost F2 sits
# at 2640 Hz against a ~830 Hz consensus, a ratio of about 3.2.
FORMANT_IDENTITY_TOLERANCE_RATIO = 1.25
# Weight of the identity cost, in the same dimensionless units as the
# roughness term. In the #476 table (``spaa-male-u``) the plausibility floor
# already rejects the lost-F2 winners (F3 - F2 ~ 220-230 Hz); the weight covers
# a lost-F2 candidate that still passes the spacing checks. On that table's
# numbers the F2 term alone costs (ln(2640 / 830) - ln(1.25)) ** 2 ~ 0.87 per
# unit weight, and it must overcome a roughness advantage of
# 7.73 - 2.91 = 4.82 over 6250 Hz and 8.38 - 2.91 = 5.47 over 5250 Hz, so any
# weight above ~6.3 flips that choice. 12 leaves a margin of about 1.9.
# Provisional: the #487 campaign confirms it against the KlattGrid anchors.
FORMANT_IDENTITY_WEIGHT = 12.0
# Bandwidth cost. Burg fits ``max_number_of_formants`` pole pairs below the
# ceiling. When the ceiling is too low to hold that many resonances, the
# surplus pole lands between two real formants as a broad, weak peak and takes
# an F1-F3 slot, pushing the real formant up a slot (#749). The candidate's
# cost is ``FORMANT_BANDWIDTH_WEIGHT * sum_k excess_k ** 2`` over F1-F3, where
# ``excess_k = max(0, ln(bandwidth_k / FORMANT_BANDWIDTH_LIMIT_HZ))`` and
# ``bandwidth_k`` is the median Burg bandwidth over the frames where formant k
# is defined.
#
# On the three #749 klattwerk sketches (F0 110 Hz, dispersion 1050-1150 Hz)
# the low ceilings that misread F2 or F3 had a median bandwidth of 945-1537 Hz
# in the misread slot. They were smoother than the correct ceilings by
# 0.001-0.01 roughness units and had zero identity cost, so neither of the
# other terms could separate them. The ceilings the search picks with this
# term (5000, 5500 and 5750 Hz) have F1-F3 bandwidths of at most 278 Hz. A
# correct track can still carry one broad slot (110/1150/u at 5250 Hz: F3 is
# 40 Hz off target with a 1802 Hz bandwidth), so the term adds cost instead of
# excluding the candidate. The 600 Hz limit lies between those two groups, and
# a 945 Hz slot costs about 2.5 at weight 12.
# The weight matches ``FORMANT_IDENTITY_WEIGHT``.
FORMANT_BANDWIDTH_LIMIT_HZ = 600.0
FORMANT_BANDWIDTH_WEIGHT = 12.0


FormantMedians = tuple[float, float, float]


@dataclass(frozen=True)
class _TrackScore:
    """Roughness cost and F1-F3 track and bandwidth medians from one sampling pass.

    ``roughness`` is the median-normalized roughness plus the NaN penalty.
    ``medians`` holds each formant's median over its finite samples, NaN when a
    formant has none. ``bandwidths`` holds each formant's median over the
    defined bandwidths at the same samples, NaN when none is defined.
    """

    roughness: float
    medians: FormantMedians
    bandwidths: FormantMedians


def _sample_track(read: Callable[[int, float], float], index: int, times: np.ndarray) -> np.ndarray:
    return np.array([read(index, t) for t in times])


def _median_or_nan(values: np.ndarray) -> float:
    """Median of the defined readings in *values*; NaN when none is defined."""
    defined = values[~np.isnan(values)]
    return float(np.median(defined)) if len(defined) else math.nan


def _score_formant_track(
    formant: parselmouth.Formant,
    voiced_times: np.ndarray,
) -> _TrackScore:
    """Score a formant analysis by frame-to-frame F1-F3 roughness cost.

    Lower scores indicate smoother (more physically plausible) formant tracks.
    Each NaN/missing value adds a fixed penalty. The same samples also yield
    each formant's track median, which the corridor search uses for its
    plausibility floor and identity-continuity cost.

    The per-formant roughness is **median-normalized** before summing: each
    track's squared frame-to-frame diffs are divided by that track's median
    frequency squared, so every formant contributes a dimensionless *relative*
    roughness. Without this, raw-Hz squared diffs let F3 (the highest-frequency,
    largest-absolute-magnitude formant) dominate the sum, and because a lower
    Burg ceiling compresses every formant toward lower absolute frequencies it
    systematically accrues a smaller raw-Hz cost — biasing the corridor search
    toward lower ceilings regardless of true track smoothness (issue #432). This
    matches the per-formant normalization in the Escudero et al. corridor
    method that ``_select_formant_analysis_corridor`` implements. Median (rather
    than per-frame log-Hz) normalization uses one robust scale per track, so a
    single outlier frame cannot rescale its neighbors' contributions.

    Ceiling selection deliberately does not reuse ``is_formant_within_ceiling``:
    an out-of-band reading (the #421 case) inflates the *relative* roughness
    cost past the NaN penalty — a 14 kHz spike against a ~2.8 kHz median costs
    ~32 in normalized units, versus ``FORMANT_TRACK_NAN_PENALTY`` (4.0, a spike
    to ~2.4x the median) for honestly leaving the frame undefined — so a
    ceiling that fabricates a large finite reading loses to one that reports a
    NaN for the same frame, and the spike ceiling loses the search on its own.
    The extraction paths apply the stricter ceiling guard once a ceiling has
    been chosen.
    """
    total_cost = 0.0
    medians: list[float] = []
    bandwidths: list[float] = []

    for formant_index in (1, 2, 3):
        values = _sample_track(formant.get_value_at_time, formant_index, voiced_times)
        nan_mask = np.isnan(values)
        total_cost += float(np.sum(nan_mask)) * FORMANT_TRACK_NAN_PENALTY
        valid = values[~nan_mask]
        median = _median_or_nan(valid)
        medians.append(median)
        defined_times = voiced_times[~nan_mask]
        widths = _sample_track(formant.get_bandwidth_at_time, formant_index, defined_times)
        # One undefined bandwidth makes the median NaN, which keeps the broad-slot
        # trigger off, so the search for F1-F3 is the one before the F4 refit.
        bandwidths.append(float(np.median(widths)) if len(widths) else math.nan)
        if len(valid) > 1:
            diffs = np.diff(valid)
            # Normalize per formant so tracks are compared on relative
            # (dimensionless) roughness. A non-positive median is a degenerate
            # track (real formants are positive) with no meaningful roughness
            # scale; contribute nothing rather than a raw-Hz sum that is not
            # commensurable with the normalized sibling candidates. Its NaN
            # penalties above still count.
            if median > 0.0:
                total_cost += float(np.sum((diffs / median) ** 2))

    return _TrackScore(
        roughness=total_cost,
        medians=(medians[0], medians[1], medians[2]),
        bandwidths=(bandwidths[0], bandwidths[1], bandwidths[2]),
    )


def _is_plausible_track(medians: FormantMedians, ceiling_hz: float) -> bool:
    """Return True unless the F1-F3 track medians are acoustically impossible.

    All three medians must be finite, positive and at most the ceiling, fall
    inside the ``PLAUSIBLE_F*_RANGE_HZ`` bands, and keep F1 < F2 < F3 with at
    least ``PLAUSIBLE_MIN_F2_F1_SPACING_HZ`` and
    ``PLAUSIBLE_MIN_F3_F2_SPACING_HZ`` between neighbors.
    """
    f1, f2, f3 = medians
    if not all(math.isfinite(value) and 0.0 < value <= ceiling_hz for value in medians):
        return False
    bands = (PLAUSIBLE_F1_RANGE_HZ, PLAUSIBLE_F2_RANGE_HZ, PLAUSIBLE_F3_RANGE_HZ)
    if not all(low <= value <= high for value, (low, high) in zip(medians, bands, strict=True)):
        return False
    return f2 - f1 >= PLAUSIBLE_MIN_F2_F1_SPACING_HZ and f3 - f2 >= PLAUSIBLE_MIN_F3_F2_SPACING_HZ


def _identity_cost(medians: FormantMedians, consensus: FormantMedians | None) -> float:
    """Weighted squared log distance of a candidate's medians from the consensus.

    Only the part of each log distance beyond
    ``FORMANT_IDENTITY_TOLERANCE_RATIO`` counts.
    """
    if consensus is None:
        return 0.0
    tolerance = math.log(FORMANT_IDENTITY_TOLERANCE_RATIO)
    return FORMANT_IDENTITY_WEIGHT * sum(
        max(0.0, abs(math.log(median / center)) - tolerance) ** 2
        for median, center in zip(medians, consensus, strict=True)
    )


def _bandwidth_cost(bandwidths: FormantMedians) -> float:
    """Weighted squared log excess of F1-F3 median bandwidths over the limit.

    A NaN bandwidth (a formant with no defined frame) costs nothing here; the
    NaN penalty and the plausibility floor already handle that track.
    """
    limit = FORMANT_BANDWIDTH_LIMIT_HZ
    return FORMANT_BANDWIDTH_WEIGHT * sum(
        max(0.0, math.log(width / limit)) ** 2 for width in bandwidths if math.isfinite(width)
    )


@dataclass(frozen=True)
class _CorridorCandidate:
    """One scored ceiling inside a corridor search."""

    formant: parselmouth.Formant
    formant_ceiling_hz: float
    track: _TrackScore
    plausible: bool


# Same-ceiling F4 refit (#1351). A five-formant Burg fit can put a broad pole in the
# fourth slot and the fourth resonance in the fifth, so the saved F4 falls between the
# real F3 and F4. When the winning fit has five formants and shows that pattern, the
# search refits four formants at the same ceiling and takes only F4 from the refit: the
# refit raises F1-F3 by a few percent, which made saved F3 worse on the Hillenbrand
# vowels. Every threshold below was chosen on those 1,668 vowels
# (docs/validation-method-changes.md).
F4_RETRY_ORDER = 5
# The pattern: a median F4 bandwidth above this, and a median F5 bandwidth at most
# ``FORMANT_BANDWIDTH_LIMIT_HZ``.
F4_RETRY_BANDWIDTH_HZ = 900.0
# The pattern must also show one of two stronger signs: an F4 median at most this far
# above the F3 median, or a median F4 bandwidth of at least F4_RETRY_WIDE_BANDWIDTH_HZ.
F4_RETRY_MAX_F4_F3_GAP_HZ = 850.0
F4_RETRY_WIDE_BANDWIDTH_HZ = 1100.0


@dataclass(frozen=True)
class _UsableFormant:
    """One formant's readings at or below the ceiling and its median bandwidth over them."""

    values: np.ndarray
    bandwidth_hz: float


def _usable_formant(
    candidate: _CorridorCandidate,
    index: int,
    voiced_times: np.ndarray,
    in_band: Callable[[float, float], bool],
) -> _UsableFormant:
    """Read formant *index* where *in_band* accepts it at the candidate's ceiling.

    *in_band* is ``formant_analysis.is_formant_within_ceiling``, the rule the saved
    whole-recording medians use, so the frequency and bandwidth medians read the frames
    that the saved F4 reads.
    """
    formant = candidate.formant
    values = _sample_track(formant.get_value_at_time, index, voiced_times)
    usable = np.array(
        [in_band(value, candidate.formant_ceiling_hz) for value in values], dtype=bool
    )
    widths = _sample_track(formant.get_bandwidth_at_time, index, voiced_times[usable])
    return _UsableFormant(values[usable], _median_or_nan(widths))


def _has_broad_f4(
    best: _CorridorCandidate,
    voiced_times: np.ndarray,
    *,
    in_band: Callable[[float, float], bool],
) -> bool:
    """True when the winner's F4 is broad and a narrow resonance sits in the fifth slot."""
    f4 = _usable_formant(best, 4, voiced_times, in_band)
    f5 = _usable_formant(best, 5, voiced_times, in_band)
    if not (
        f4.bandwidth_hz > F4_RETRY_BANDWIDTH_HZ and f5.bandwidth_hz <= FORMANT_BANDWIDTH_LIMIT_HZ
    ):
        return False
    gap = _median_or_nan(f4.values) - best.track.medians[2]
    return gap <= F4_RETRY_MAX_F4_F3_GAP_HZ or f4.bandwidth_hz >= F4_RETRY_WIDE_BANDWIDTH_HZ


def _ranking_cost(candidate: _CorridorCandidate, consensus: FormantMedians | None) -> float:
    """Roughness plus identity-continuity plus bandwidth cost of a plausible candidate."""
    return (
        candidate.track.roughness
        + _identity_cost(candidate.track.medians, consensus)
        + _bandwidth_cost(candidate.track.bandwidths)
    )


def _adopt_f4_refit(
    best: _CorridorCandidate,
    refit: _CorridorCandidate,
    voiced_times: np.ndarray,
    *,
    in_band: Callable[[float, float], bool],
) -> bool:
    """Return whether the four-formant refit supplies F4 in place of the winner's.

    The refit must have plausible F1-F3 medians, each within
    ``FORMANT_IDENTITY_TOLERANCE_RATIO`` of the winner's, so that its fourth slot holds
    the next resonance above the same F3. Its median F4 over usable frames must be above
    the winner's median F3, which stays the saved F3, and its median F4 bandwidth over
    those frames must be below the winner's; a refit with no usable F4 has NaN medians
    and fails.
    """
    if not refit.plausible or _identity_cost(refit.track.medians, best.track.medians) > 0:
        return False
    f4 = _usable_formant(refit, 4, voiced_times, in_band)
    if not _median_or_nan(f4.values) > best.track.medians[2]:
        return False
    return f4.bandwidth_hz < _usable_formant(best, 4, voiced_times, in_band).bandwidth_hz


def _consensus_medians(candidates: list[_CorridorCandidate]) -> FormantMedians | None:
    """Median of each formant's track median across plausible *candidates*.

    The median is taken over log frequencies, the scale the identity cost
    measures distance on. With an odd count this is the ordinary median; with
    an even count it is the geometric mean of the two middle values, so an even
    split between two groups (for example one honest and one lost-F2 track)
    leaves both groups the same identity cost instead of favoring the higher
    one. Returns None when no candidate is plausible, which leaves the identity
    cost at zero for the whole search.
    """
    medians = [candidate.track.medians for candidate in candidates if candidate.plausible]
    if not medians:
        return None
    f1, f2, f3 = (float(np.exp(np.median(np.log(column)))) for column in zip(*medians, strict=True))
    return (f1, f2, f3)
