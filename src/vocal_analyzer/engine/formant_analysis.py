"""Shared helpers for Burg formant extraction configuration."""

from __future__ import annotations

import logging
import math
from collections.abc import Iterable
from dataclasses import dataclass

import numpy as np
import parselmouth

from vocal_analyzer.engine import formant_scoring

LOW_FORMANT_CEILING_HZ = 5000.0
MID_FORMANT_CEILING_HZ = 5250.0
HIGH_FORMANT_CEILING_HZ = 5500.0

CORRIDOR_CEILINGS_HZ = (4500, 4750, 5000, 5250, 5500, 5750, 6000, 6250, 6500)
# Coarse-to-fine stride over ``CORRIDOR_CEILINGS_HZ``: the coarse pass samples
# every ``CORRIDOR_COARSE_STRIDE``-th grid point (2 -> 4500/5000/5500/6000/6500,
# five Burg evaluations), then a refine pass evaluates the un-sampled 250 Hz
# neighbors bracketing the coarse winner. The winner is always one of the
# original nine grid ceilings.
CORRIDOR_COARSE_STRIDE = 2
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
    reduced_order_search_ran: bool = False
    f4_retry_ran: bool = False

    def __post_init__(self) -> None:
        if self.formant_ceiling_hz <= 0:
            raise ValueError(f"formant_ceiling_hz must be positive, got {self.formant_ceiling_hz}")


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
    reduced_order_search_ran: bool = False
    f4_retry_ran: bool = False


def _select_formant_analysis_corridor(
    sound: parselmouth.Sound,
    voiced_times: np.ndarray,
    *,
    max_number_of_formants: int,
) -> _CorridorSelection | None:
    """Return the lowest-cost corridor candidate via a coarse-to-fine search.

    A coarse pass scores every ``CORRIDOR_COARSE_STRIDE``-th ceiling on the
    grid, then a refine pass scores the un-sampled 250 Hz neighbors bracketing
    the coarse winner. Each ceiling and model order is Burg-analyzed and scored
    at most once (memoized), so the winner is always one of the original
    ``CORRIDOR_CEILINGS_HZ`` grid points. For a strictly unimodal cost curve
    this returns the same ceiling as the exhaustive sweep while doing six or
    seven Burg evaluations per order instead of nine (five coarse, plus one refine
    neighbor at a grid edge or two in the interior). Bounded drift can only
    appear where the cost curve is non-unimodal (more than one local minimum)
    across the grid. If every coarse candidate fails, a rescue pass tries the
    remaining un-sampled ceilings before giving up, so total failure still
    means all nine candidates were attempted — identical to the exhaustive
    sweep's failure behavior.

    A candidate's cost is its ``formant_scoring._score_formant_track`` roughness plus an
    identity-continuity cost (``formant_scoring.FORMANT_IDENTITY_WEIGHT``) against the
    consensus of the plausible coarse candidates' track medians, plus a
    bandwidth cost (``formant_scoring.FORMANT_BANDWIDTH_WEIGHT``) for an F1-F3 slot filled by a
    broad surplus pole (#749). If the original order's coarse winner has an
    F1-F3 bandwidth above the existing limit, the search also evaluates one
    fewer pole pair. Each order refines against its own coarse consensus and
    retains all its candidates. Final identity costs use each candidate's own
    order's plausible coarse consensus. Candidates that fail
    ``formant_scoring._is_plausible_track`` are excluded from ranking (#476, #421). If no
    scored candidate is plausible, the search ranks all of them by roughness
    alone and logs a warning rather than failing. Candidates are ranked by
    ``(cost, grid index, descending model order)``, so an exact tie resolves to
    the lower ceiling and then the original order. A five-formant winner with
    a broad F4 gets one four-formant comparison at that ceiling (#1351).
    """
    scored: dict[tuple[int, int], formant_scoring._CorridorCandidate | None] = {}
    consensus_by_order: dict[int, formant_scoring.FormantMedians | None] = {}

    def evaluate(order: int, index: int) -> None:
        """Burg-analyze and score one model order and grid ceiling (memoized).

        Stores ``None`` for a benign per-candidate failure so a later valid
        ceiling can still win; no ceiling is ever Burg-analyzed or scored twice
        at the same order within one search.
        """
        key = (order, index)
        if key in scored:
            return

        ceiling = CORRIDOR_CEILINGS_HZ[index]
        try:
            formant = sound.to_formant_burg(
                maximum_formant=float(ceiling),
                max_number_of_formants=order,
            )
            track = formant_scoring._score_formant_track(formant, voiced_times)
        except parselmouth.PraatError:
            # A Praat failure in either ``to_formant_burg`` (analysis) or
            # ``get_value_at_time`` inside scoring: a per-candidate problem.
            # Skip this ceiling and try the next.
            logger.debug(
                "Corridor candidate %.0f Hz failed during Burg analysis.",
                float(ceiling),
                exc_info=True,
            )
            scored[key] = None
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
            scored[key] = None
            return

        plausible = formant_scoring._is_plausible_track(track.medians, float(ceiling))
        if not plausible:
            logger.info(
                "Corridor candidate %.0f Hz excluded as implausible "
                "(F1 %.0f Hz, F2 %.0f Hz, F3 %.0f Hz).",
                float(ceiling),
                *track.medians,
            )
        scored[key] = formant_scoring._CorridorCandidate(
            formant=formant,
            formant_ceiling_hz=float(ceiling),
            track=track,
            plausible=plausible,
        )

    def rank(keys: Iterable[tuple[int, int]]) -> tuple[int, int] | None:
        """Return the best scored model order and grid index among *keys*, or None.

        Plausible candidates rank by roughness plus identity and bandwidth;
        otherwise they rank by roughness alone. Ties use the grid index, then
        descending model order.
        """
        candidates = [
            (key, candidate) for key in keys if (candidate := scored.get(key)) is not None
        ]
        plausible = [(key, candidate) for key, candidate in candidates if candidate.plausible]
        if plausible:
            return min(
                plausible,
                key=lambda item: (
                    formant_scoring._ranking_cost(item[1], consensus_by_order[item[0][0]]),
                    item[0][1],
                    -item[0][0],
                ),
            )[0]
        if candidates:
            return min(
                candidates,
                key=lambda item: (item[1].track.roughness, item[0][1], -item[0][0]),
            )[0]
        return None

    ceiling_count = len(CORRIDOR_CEILINGS_HZ)
    coarse_indices = range(0, ceiling_count, CORRIDOR_COARSE_STRIDE)

    orders = [max_number_of_formants]
    for index in coarse_indices:
        evaluate(max_number_of_formants, index)
    consensus_by_order[max_number_of_formants] = formant_scoring._consensus_medians(
        [candidate for candidate in scored.values() if candidate is not None]
    )
    coarse_best = rank(scored)
    coarse_winner = scored[coarse_best] if coarse_best is not None else None
    if coarse_winner is not None and any(
        width > formant_scoring.FORMANT_BANDWIDTH_LIMIT_HZ
        for width in coarse_winner.track.bandwidths
    ):
        orders.append(max_number_of_formants - 1)

    for order in orders:
        for index in coarse_indices:
            evaluate(order, index)
        consensus_by_order[order] = formant_scoring._consensus_medians(
            [
                candidate
                for index in coarse_indices
                if (candidate := scored[(order, index)]) is not None
            ]
        )
        coarse_best = rank((order, index) for index in coarse_indices)
        if coarse_best is not None:
            # Refine pass: score the un-sampled 250 Hz neighbors that bracket
            # this order's coarse winner.
            for neighbor in (coarse_best[1] - 1, coarse_best[1] + 1):
                if 0 <= neighbor < ceiling_count:
                    evaluate(order, neighbor)
        else:
            # Rescue pass: try the remaining ceilings when this order's whole
            # coarse pass failed.
            for index in range(ceiling_count):
                evaluate(order, index)

    best_index = rank(scored)
    if best_index is None:
        logger.warning(
            "Corridor ceiling search failed for all %d candidates.",
            ceiling_count,
        )
        return None

    order, index = best_index
    best = scored[best_index]
    assert best is not None
    f4_retry_ran = False
    if order == 5:
        width = formant_scoring._f4_median(best.formant.get_bandwidth_at_time, voiced_times)
        if width > formant_scoring.FORMANT_BANDWIDTH_LIMIT_HZ:
            f4_retry_ran = True
            evaluate(4, index)
            refit = scored[4, index]
            if (
                refit is not None
                and best.plausible
                and refit.plausible
                and formant_scoring._identity_cost(refit.track.medians, best.track.medians) == 0
                and is_formant_within_ceiling(
                    formant_scoring._f4_median(refit.formant.get_value_at_time, voiced_times),
                    best.formant_ceiling_hz,
                )
                and formant_scoring._f4_median(refit.formant.get_bandwidth_at_time, voiced_times)
                < width
            ):
                best = refit
                order = 4

    evaluated = [candidate for candidate in scored.values() if candidate is not None]
    plausible_count = sum(candidate.plausible for candidate in evaluated)
    if plausible_count == 0:
        logger.warning(
            "Corridor ceiling search found no plausible candidate among %d; "
            "ranking by roughness alone.",
            len(evaluated),
        )
    identity = (
        formant_scoring._identity_cost(best.track.medians, consensus_by_order.get(order))
        if best.plausible
        else 0.0
    )
    bandwidth = formant_scoring._bandwidth_cost(best.track.bandwidths) if best.plausible else 0.0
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
        reduced_order_search_ran=len(orders) > 1 or f4_retry_ran,
        f4_retry_ran=f4_retry_ran,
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
                reduced_order_search_ran=corridor_selection.reduced_order_search_ran,
                f4_retry_ran=corridor_selection.f4_retry_ran,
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
