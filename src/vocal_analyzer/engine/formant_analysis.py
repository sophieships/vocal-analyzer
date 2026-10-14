"""Shared helpers for Burg formant extraction configuration."""

from __future__ import annotations

import logging
import math
from collections.abc import Iterable
from dataclasses import dataclass

import numpy as np
import parselmouth

LOW_FORMANT_CEILING_HZ = 5000.0
MID_FORMANT_CEILING_HZ = 5250.0
HIGH_FORMANT_CEILING_HZ = 5500.0

CORRIDOR_CEILINGS_HZ = (4500, 4750, 5000, 5250, 5500, 5750, 6000, 6250, 6500)
# Coarse-to-fine stride over ``CORRIDOR_CEILINGS_HZ``: the coarse pass samples
# every ``CORRIDOR_COARSE_STRIDE``-th grid point (2 -> 4500/5000/5500/6000/6500,
# five Burg evaluations), then a refine pass evaluates the un-sampled 250 Hz
# neighbours bracketing the coarse winner. The winner is always one of the
# original nine grid ceilings.
CORRIDOR_COARSE_STRIDE = 2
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
# It penalises a ceiling whose tracker put a different resonance in a formant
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

logger = logging.getLogger(__name__)


def is_formant_within_ceiling(value: float, ceiling_hz: float) -> bool:
    """Return True if a Burg formant reading is a usable in-band frequency.

    Praat's Burg tracker resamples to twice the ceiling it is given and
    resolves formant candidates up to that ceiling, so a value above the
    ceiling is physically impossible; values at or below it are accepted (the
    inclusive boundary is deliberate). At least one Linux CI Praat build has
    emitted out-of-band frequencies — issue #421, where a per-vowel median
    came back as 14050.9 Hz under a corridor ceiling of at most 6.5 kHz (root
    cause still under investigation there). Treat such readings like a NaN so
    spurious out-of-band samples cannot dominate a formant median.

    ``math.isfinite`` also rejects ``inf``/``-inf`` (stricter than a bare
    ``not isnan``), and a non-positive frequency is never a real formant.
    """
    return math.isfinite(value) and 0.0 < value <= ceiling_hz


def is_out_of_band_formant(value: float, ceiling_hz: float) -> bool:
    """True if a reading is a real frequency above the ceiling (impossible).

    Distinguishes the #421 out-of-band case from an ordinary undefined (NaN)
    reading so callers can count and warn on only the anomalous drops — an
    undefined formant is routine, an above-ceiling one signals a defective
    engine build.
    """
    return math.isfinite(value) and value > ceiling_hz


@dataclass(frozen=True)
class PreparedFormantAnalysis:
    """An already-computed Burg formant analysis bundled with the ceiling used to produce it."""

    formant: parselmouth.Formant
    formant_ceiling_hz: float
    # True only when the corridor ceiling search chose the ceiling; a fixed
    # ``max_formant`` or the pitch heuristic leaves it False.
    ceiling_search_ran: bool = False

    def __post_init__(self) -> None:
        if self.formant_ceiling_hz <= 0:
            raise ValueError(f"formant_ceiling_hz must be positive, got {self.formant_ceiling_hz}")


FormantMedians = tuple[float, float, float]


@dataclass(frozen=True)
class _TrackScore:
    """Roughness cost and F1-F3 track and bandwidth medians from one sampling pass.

    ``roughness`` is the median-normalised roughness plus the NaN penalty.
    ``medians`` holds each formant's median over its finite samples, NaN when a
    formant has none. ``bandwidths`` holds each formant's median bandwidth over
    the same samples, NaN when a formant has none.
    """

    roughness: float
    medians: FormantMedians
    bandwidths: FormantMedians


@dataclass(frozen=True)
class _CorridorSelection:
    """Winning result from corridor ceiling search.

    ``score`` is the winner's roughness cost (roughness plus NaN penalty),
    ``identity`` its identity-continuity cost and ``bandwidth`` its bandwidth
    cost; the search ranks plausible candidates by their sum. ``identity`` is
    0.0 when no consensus exists, and ``identity`` and ``bandwidth`` are 0.0
    when the winner came from the all-implausible fallback. ``plausible`` counts the
    candidates that passed the plausibility floor out of the ``evaluated``
    candidates that were scored without error.
    """

    formant: parselmouth.Formant
    formant_ceiling_hz: float
    score: float
    identity: float = 0.0
    bandwidth: float = 0.0
    plausible: int = 0
    evaluated: int = 0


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
    method that ``select_formant_ceiling_corridor`` implements. Median (rather
    than per-frame log-Hz) normalization uses one robust scale per track, so a
    single outlier frame cannot rescale its neighbours' contributions.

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
        values = np.array([formant.get_value_at_time(formant_index, t) for t in voiced_times])
        nan_mask = np.isnan(values)
        total_cost += float(np.sum(nan_mask)) * FORMANT_TRACK_NAN_PENALTY
        valid = values[~nan_mask]
        median = float(np.median(valid)) if len(valid) else math.nan
        medians.append(median)
        defined_times = voiced_times[~nan_mask]
        widths = np.array([formant.get_bandwidth_at_time(formant_index, t) for t in defined_times])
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
    ``PLAUSIBLE_MIN_F3_F2_SPACING_HZ`` between neighbours.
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
        max(0.0, abs(math.log(median / centre)) - tolerance) ** 2
        for median, centre in zip(medians, consensus, strict=True)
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


def _ranking_cost(candidate: _CorridorCandidate, consensus: FormantMedians | None) -> float:
    """Roughness plus identity-continuity plus bandwidth cost of a plausible candidate."""
    return (
        candidate.track.roughness
        + _identity_cost(candidate.track.medians, consensus)
        + _bandwidth_cost(candidate.track.bandwidths)
    )


def _consensus_medians(candidates: list[_CorridorCandidate]) -> FormantMedians | None:
    """Median of each formant's track median across plausible *candidates*.

    The median is taken over log frequencies, the scale the identity cost
    measures distance on. With an odd count this is the ordinary median; with
    an even count it is the geometric mean of the two middle values, so an even
    split between two groups (for example one honest and one lost-F2 track)
    leaves both groups the same identity cost instead of favouring the higher
    one. Returns None when no candidate is plausible, which leaves the identity
    cost at zero for the whole search.
    """
    medians = [candidate.track.medians for candidate in candidates if candidate.plausible]
    if not medians:
        return None
    f1, f2, f3 = (float(np.exp(np.median(np.log(column)))) for column in zip(*medians, strict=True))
    return (f1, f2, f3)


def _select_formant_analysis_corridor(
    sound: parselmouth.Sound,
    voiced_times: np.ndarray,
    *,
    max_number_of_formants: int,
) -> _CorridorSelection | None:
    """Return the lowest-cost corridor candidate via a coarse-to-fine search.

    A coarse pass scores every ``CORRIDOR_COARSE_STRIDE``-th ceiling on the
    grid, then a refine pass scores the un-sampled 250 Hz neighbours bracketing
    the coarse winner. Each ceiling is Burg-analysed and scored at most once
    (memoized), so the winner is always one of the original
    ``CORRIDOR_CEILINGS_HZ`` grid points. For a strictly unimodal cost curve
    this returns the same ceiling as the exhaustive sweep while doing six or
    seven Burg evaluations instead of nine (five coarse, plus one refine
    neighbour at a grid edge or two in the interior). Bounded drift can only
    appear where the cost curve is non-unimodal (more than one local minimum)
    across the grid. If every coarse candidate fails, a rescue pass tries the
    remaining un-sampled ceilings before giving up, so total failure still
    means all nine candidates were attempted — identical to the exhaustive
    sweep's failure behavior.

    A candidate's cost is its ``_score_formant_track`` roughness plus an
    identity-continuity cost (``FORMANT_IDENTITY_WEIGHT``) against the
    consensus of the plausible coarse candidates' track medians, plus a
    bandwidth cost (``FORMANT_BANDWIDTH_WEIGHT``) for an F1-F3 slot filled by a
    broad surplus pole (#749). The coarse
    consensus is computed once, after the whole coarse pass, and the refine
    neighbours are costed against it, so the winner does not depend on the
    order in which ceilings are evaluated. Candidates that fail
    ``_is_plausible_track`` are excluded from ranking (#476, #421). If no
    scored candidate is plausible, the search ranks all of them by roughness
    alone and logs a warning rather than failing. Candidates are ranked by
    ``(cost, grid index)``, so an exact tie resolves to the lower ceiling.
    """
    scored: dict[int, _CorridorCandidate | None] = {}

    def evaluate(index: int) -> None:
        """Burg-analyse and score the ceiling at grid *index* (memoized).

        Stores ``None`` for a benign per-candidate failure so a later valid
        ceiling can still win; no ceiling is ever Burg-analysed or scored twice
        within one search.
        """
        if index in scored:
            return

        ceiling = CORRIDOR_CEILINGS_HZ[index]
        try:
            formant = sound.to_formant_burg(
                maximum_formant=float(ceiling),
                max_number_of_formants=max_number_of_formants,
            )
            track = _score_formant_track(formant, voiced_times)
        except parselmouth.PraatError:
            # A Praat failure in either ``to_formant_burg`` (analysis) or
            # ``get_value_at_time`` inside scoring: a per-candidate problem.
            # Skip this ceiling and try the next.
            logger.debug(
                "Corridor candidate %.0f Hz failed during Burg analysis.",
                float(ceiling),
                exc_info=True,
            )
            scored[index] = None
            return
        except (TypeError, ValueError, OverflowError):
            # The numeric/domain failure modes scoring can legitimately raise
            # (degenerate arrays, overflow). Matches the project's Praat numeric
            # extraction convention (see ``voice_quality.py`` CPPS handling).
            # Skip this candidate ceiling and try the next. Anything broader —
            # a bare ``RuntimeError`` (``PraatError`` is a ``RuntimeError``
            # subclass and is caught above), ``MemoryError``,
            # ``KeyboardInterrupt`` — is an unexpected failure and must
            # propagate rather than be swallowed as a benign "candidate
            # skipped".
            logger.warning(
                "Corridor candidate %.0f Hz failed during scoring.",
                float(ceiling),
                exc_info=True,
            )
            scored[index] = None
            return

        plausible = _is_plausible_track(track.medians, float(ceiling))
        if not plausible:
            logger.info(
                "Corridor candidate %.0f Hz excluded as implausible "
                "(F1 %.0f Hz, F2 %.0f Hz, F3 %.0f Hz).",
                float(ceiling),
                *track.medians,
            )
        scored[index] = _CorridorCandidate(
            formant=formant,
            formant_ceiling_hz=float(ceiling),
            track=track,
            plausible=plausible,
        )

    def rank(indices: Iterable[int], consensus: FormantMedians | None) -> int | None:
        """Return the best scored grid index among *indices*, or None.

        Plausible candidates rank by ``(roughness + identity + bandwidth, index)``. Only
        when none is plausible do the implausible ones rank, by
        ``(roughness, index)``.
        """
        candidates = [
            (index, candidate) for index in indices if (candidate := scored.get(index)) is not None
        ]
        plausible = [(index, candidate) for index, candidate in candidates if candidate.plausible]
        if plausible:
            return min(
                plausible,
                key=lambda item: (_ranking_cost(item[1], consensus), item[0]),
            )[0]
        if candidates:
            return min(candidates, key=lambda item: (item[1].track.roughness, item[0]))[0]
        return None

    ceiling_count = len(CORRIDOR_CEILINGS_HZ)
    coarse_indices = range(0, ceiling_count, CORRIDOR_COARSE_STRIDE)

    # Coarse pass: sample every ``CORRIDOR_COARSE_STRIDE``-th grid point.
    for index in coarse_indices:
        evaluate(index)
    consensus = _consensus_medians(
        [candidate for index in coarse_indices if (candidate := scored[index]) is not None]
    )

    coarse_best = rank(coarse_indices, consensus)
    if coarse_best is not None:
        # Refine pass: score the un-sampled 250 Hz neighbours that bracket the
        # coarse winner, so an odd-index global minimum adjacent to the winner
        # is not missed.
        for neighbor in (coarse_best - 1, coarse_best + 1):
            if 0 <= neighbor < ceiling_count:
                evaluate(neighbor)
    else:
        # Rescue pass: every coarse candidate failed, so there is no winner to
        # refine around. Try the remaining un-sampled ceilings (``scored``
        # doubles as the visited-set) before giving up, preserving the
        # exhaustive sweep's contract that a lone valid ceiling anywhere on the
        # grid still wins.
        for index in range(ceiling_count):
            evaluate(index)

    best_index = rank(scored, consensus)
    if best_index is None:
        logger.warning(
            "Corridor ceiling search failed for all %d candidates.",
            ceiling_count,
        )
        return None

    evaluated = [candidate for candidate in scored.values() if candidate is not None]
    plausible_count = sum(candidate.plausible for candidate in evaluated)
    if plausible_count == 0:
        logger.warning(
            "Corridor ceiling search found no plausible candidate among %d; "
            "ranking by roughness alone.",
            len(evaluated),
        )
    best = scored[best_index]
    assert best is not None
    identity = _identity_cost(best.track.medians, consensus) if best.plausible else 0.0
    bandwidth = _bandwidth_cost(best.track.bandwidths) if best.plausible else 0.0
    logger.info(
        "Corridor ceiling search selected %.0f Hz "
        "(roughness %.3f, identity %.3f, bandwidth %.3f, plausible %d/%d).",
        best.formant_ceiling_hz,
        best.track.roughness,
        identity,
        bandwidth,
        plausible_count,
        len(evaluated),
    )
    return _CorridorSelection(
        formant=best.formant,
        formant_ceiling_hz=best.formant_ceiling_hz,
        score=best.track.roughness,
        identity=identity,
        bandwidth=bandwidth,
        plausible=plausible_count,
        evaluated=len(evaluated),
    )


def select_formant_ceiling_corridor(
    sound: parselmouth.Sound,
    voiced_times: np.ndarray,
    *,
    max_number_of_formants: int = 5,
) -> float:
    """Pick the Burg ceiling that produces the smoothest formant tracks.

    Runs a coarse-to-fine search over CORRIDOR_CEILINGS_HZ (see
    ``_select_formant_analysis_corridor``) and returns the plausible grid
    ceiling with the lowest roughness plus identity-continuity and bandwidth
    cost (Escudero et al. corridor method, with a plausibility floor).

    Raises ``parselmouth.PraatError`` if every candidate ceiling fails.
    """
    selection = _select_formant_analysis_corridor(
        sound,
        voiced_times,
        max_number_of_formants=max_number_of_formants,
    )
    if selection is None:
        raise parselmouth.PraatError("Corridor ceiling search failed for all candidates.")
    return selection.formant_ceiling_hz


def select_formant_ceiling(
    pitch_median_hz: float | None,
    *,
    max_formant: float | None = None,
) -> float:
    """Return the Burg ceiling for this sample.

    Manual overrides win. Otherwise, unknown pitch (`None` or non-positive)
    defaults to 5500 Hz. Known pitch uses these thresholds:
    `< 150.0` -> 5000 Hz, `150.0 <= x < 180.0` -> 5250 Hz, `>= 180.0` -> 5500 Hz.
    """
    if max_formant is not None:
        if max_formant <= 0:
            raise ValueError(f"max_formant must be positive, got {max_formant}")
        return float(max_formant)
    if pitch_median_hz is None or pitch_median_hz <= 0:
        return HIGH_FORMANT_CEILING_HZ
    if pitch_median_hz < 150.0:
        return LOW_FORMANT_CEILING_HZ
    # This analyzer heuristic tunes Burg ceilings; it is not the perceptual
    # pitch boundary used for masculine/androgynous/feminine range labels.
    if pitch_median_hz < 180.0:
        return MID_FORMANT_CEILING_HZ
    return HIGH_FORMANT_CEILING_HZ


def prepare_formant_analysis(
    sound: parselmouth.Sound,
    *,
    pitch_median_hz: float | None = None,
    max_formant: float | None = None,
    max_number_of_formants: int = 5,
    optimize_ceiling: bool = True,
    voiced_times: np.ndarray | None = None,
) -> PreparedFormantAnalysis:
    """Build one Burg formant analysis object using the selected ceiling.

    When *optimize_ceiling* is True, *max_formant* is None, and *voiced_times*
    contains at least two voiced timestamps, selects the ceiling via corridor
    optimization (Escudero et al.) rather than the 3-tier pitch-based
    heuristic. Falls back to the heuristic when corridor optimization is
    disabled, unavailable, or all candidates fail.

    Raises ``parselmouth.PraatError`` (after logging the ceiling) if Burg
    analysis fails on the given audio.
    """
    corridor_reason: str | None = None
    if not optimize_ceiling:
        corridor_reason = "optimization disabled"
    elif max_formant is not None:
        corridor_reason = "explicit max_formant override"
    elif voiced_times is None:
        corridor_reason = "voiced_times unavailable"
    elif len(voiced_times) < 2:
        corridor_reason = "need at least 2 voiced time points"

    if corridor_reason is None:
        assert voiced_times is not None
        corridor_selection = _select_formant_analysis_corridor(
            sound,
            voiced_times,
            max_number_of_formants=max_number_of_formants,
        )
        if corridor_selection is not None:
            return PreparedFormantAnalysis(
                formant=corridor_selection.formant,
                formant_ceiling_hz=corridor_selection.formant_ceiling_hz,
                ceiling_search_ran=True,
            )
        logger.info("Falling back to heuristic formant ceiling after corridor failure.")
    elif optimize_ceiling:
        logger.info(
            "Skipping corridor ceiling optimization: %s; using heuristic ceiling.",
            corridor_reason,
        )

    formant_ceiling_hz = select_formant_ceiling(
        pitch_median_hz,
        max_formant=max_formant,
    )
    try:
        formant = sound.to_formant_burg(
            maximum_formant=formant_ceiling_hz,
            max_number_of_formants=max_number_of_formants,
        )
    except parselmouth.PraatError:
        logger.warning(
            "Burg formant analysis failed at %.0f Hz ceiling.",
            formant_ceiling_hz,
            exc_info=True,
        )
        raise
    return PreparedFormantAnalysis(
        formant=formant,
        formant_ceiling_hz=formant_ceiling_hz,
    )
