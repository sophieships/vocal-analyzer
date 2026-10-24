"""Registered pole, response and blind-slot diagnostics for static Klattwerk vowels."""

from __future__ import annotations

import hashlib
from dataclasses import asdict
from itertools import combinations, pairwise
from pathlib import Path
from typing import Any

import numpy as np
import parselmouth
from scipy.signal import find_peaks

from benchmarks.download import _hash_file
from benchmarks.normalize import TARGET_SAMPLE_RATE

CHECKER_CONFIG = {"n_formants": 5, "ceiling_hz": 6500.0, "f0_hz": None}


def peak_diagnostics(frequencies: np.ndarray, levels: np.ndarray) -> list[dict[str, Any]]:
    """Find sampled maxima and first absolute half-power crossings on either side."""
    if not np.isfinite(frequencies).all() or not (np.isfinite(levels) | np.isneginf(levels)).all():
        raise ValueError("Unexpected non-finite spectrum")
    result = []
    for index in find_peaks(levels)[0]:
        if not 50 <= frequencies[index] <= 6500:
            continue
        level = levels[index] - 10 * np.log10(2)
        crossings = []
        for step in (-1, 1):
            outside = index + step
            while 0 <= outside < len(levels) and levels[outside] > level:
                outside += step
            crossing = None
            status = "missing"
            if 0 <= outside < len(levels):
                inside = outside - step
                if np.isfinite(levels[outside]):
                    fraction = (level - levels[inside]) / (levels[outside] - levels[inside])
                    crossing = float(
                        frequencies[inside]
                        + fraction * (frequencies[outside] - frequencies[inside])
                    )
                    status = "linear-dB-interpolation"
                else:
                    status = "nonfinite-bracket"
            crossings.append({"frequency_hz": crossing, "status": status})
        left, right = (c["frequency_hz"] for c in crossings)
        result.append(
            {
                "frequency_hz": float(frequencies[index]),
                "level_db": float(levels[index]),
                "half_power_level_db": float(level),
                "crossings": dict(zip(("left", "right"), crossings, strict=True)),
                "width_hz": right - left if left is not None and right is not None else None,
                "missing_sides": [
                    side
                    for side, crossing in zip(("left", "right"), crossings, strict=True)
                    if crossing["frequency_hz"] is None
                ],
            }
        )
    return result


def ordered_assignments(estimates: list[float | None], poles: list[float]) -> dict[str, Any]:
    """Report separate cardinalities without penalties, relabeling or identity claims."""
    finite = [i for i, value in enumerate(estimates) if value is not None and np.isfinite(value)]
    result = {}
    for k in range(1, min(len(finite), len(poles)) + 1):
        candidates = []
        for slots in combinations(finite, k):
            values = [estimates[i] for i in slots]
            if any(a >= b for a, b in pairwise(values)):
                continue
            for targets in combinations(range(len(poles)), k):
                nominal = [poles[j] for j in targets]
                if any(a >= b for a, b in pairwise(nominal)):
                    continue
                errors = [float(a - b) for a, b in zip(values, nominal, strict=True)]
                candidates.append(
                    {
                        "slots": [i + 1 for i in slots],
                        "poles": [j + 1 for j in targets],
                        "signed_residuals_hz": errors,
                        "rms_residual_hz": float(np.sqrt(np.mean(np.square(errors)))),
                        "omitted_slots": [i + 1 for i in range(5) if i not in slots],
                        "omitted_poles": [j + 1 for j in range(5) if j not in targets],
                    }
                )
        candidates.sort(
            key=lambda c: (c["rms_residual_hz"], tuple(zip(c["slots"], c["poles"], strict=True)))
        )
        best, second = (candidates[i] if i < len(candidates) else None for i in range(2))
        result[str(k)] = {
            "state": "available" if best is not None else "unresolved",
            "admissible_pairings": len(candidates),
            "best": best,
            "second": second,
            "margin_hz": second["rms_residual_hz"] - best["rms_residual_hz"]
            if second is not None
            else None,
        }
    return {"cardinalities": result, "identity": "unresolved"}


def filter_diagnostics(poles: list[float], bandwidths: list[float], f0: float) -> dict[str, Any]:
    """Invert implemented coefficients and describe the registered source-free grid."""
    from klattwerk.model.resonator import cascade_response, resonator_coeffs

    fs = 48000
    if (
        len(poles) != 5
        or len(bandwidths) != 5
        or not 50 <= f0 <= 500
        or any(a >= b for a, b in pairwise(poles))
        or any(not 50 <= f <= 0.45 * fs for f in poles)
        or any(not 10 <= b <= 1500 for b in bandwidths)
    ):
        raise ValueError("Fixture violates registered operating bounds")
    sections = []
    for frequency, bandwidth in zip(poles, bandwidths, strict=True):
        coefficients = resonator_coeffs(frequency, bandwidth, fs)
        roots = np.roots([1.0, -coefficients.b, -coefficients.c])
        if not np.isfinite(list(asdict(coefficients).values())).all() or not (abs(roots) < 1).all():
            raise ValueError("Nonfinite coefficients or unstable section")
        root = roots[np.argmax(roots.imag)]
        realized_f = float(np.angle(root) * fs / (2 * np.pi))
        realized_b = float(-np.log(abs(root)) * fs / np.pi)
        sections.append(
            {
                "declared_frequency_hz": frequency,
                "declared_bandwidth_hz": bandwidth,
                "coefficients": asdict(coefficients),
                "roots": [[float(r.real), float(r.imag)] for r in roots],
                "stable": True,
                "realized_frequency_hz": realized_f,
                "realized_bandwidth_hz": realized_b,
                "frequency_residual_hz": realized_f - frequency,
                "bandwidth_residual_hz": realized_b - bandwidth,
            }
        )
    if any(a["realized_frequency_hz"] >= b["realized_frequency_hz"] for a, b in pairwise(sections)):
        raise ValueError("Realized section frequencies are not strictly ascending")
    frequencies = np.arange(26001, dtype=np.float64) * 0.25
    response = cascade_response(np.asarray(poles), np.asarray(bandwidths), fs, frequencies)
    with np.errstate(divide="ignore"):
        levels = 20 * np.log10(abs(response))
    peaks = peak_diagnostics(frequencies, levels)
    for peak in peaks:
        k = max(1, int(np.floor(peak["frequency_hz"] / f0 + 0.5)))
        harmonic = k * f0
        value = cascade_response(
            np.asarray(poles), np.asarray(bandwidths), fs, np.array([harmonic])
        )
        left, right = (peak["crossings"][side]["frequency_hz"] for side in ("left", "right"))
        peak.update(
            {
                "nearest_requested_harmonic_index": k,
                "harmonic_offset_hz": peak["frequency_hz"] - harmonic,
                "harmonic_response_db": float(20 * np.log10(abs(value[0])))
                if harmonic <= 6500
                else None,
                "poles_in_half_power_interval": [
                    i + 1
                    for i, f in enumerate(poles)
                    if left is not None and right is not None and left <= f <= right
                ],
                "peaks_in_half_power_interval_hz": [
                    p["frequency_hz"]
                    for p in peaks
                    if left is not None and right is not None and left <= p["frequency_hz"] <= right
                ],
            }
        )
        peak["shared_half_power_region"] = (
            len(peak["peaks_in_half_power_interval_hz"]) > 1
            if left is not None and right is not None
            else None
        )
        peak["multiple_poles_in_peak_region"] = (
            len(peak["poles_in_half_power_interval"]) > 1
            if left is not None and right is not None
            else None
        )
        peak["merged_peak_interpretation"] = "unresolved"
    boundaries = [50, *[(a + b) / 2 for a, b in pairwise(poles)], 6500]
    cells = []
    for i, (left, right) in enumerate(pairwise(boundaries)):
        contained = [
            p["frequency_hz"]
            for p in peaks
            if left <= p["frequency_hz"] and (p["frequency_hz"] < right or i == 4)
        ]
        cells.append(
            {
                "pole": i + 1,
                "interval_hz": [left, right],
                "peaks_hz": contained,
                "distinct_peak": "present" if contained else "missing",
                "shoulder_status": "unresolved",
            }
        )
    return {
        "sections": sections,
        "domain": "valid",
        "strictly_ascending": True,
        "response": {
            "frequencies_hz": frequencies.tolist(),
            "levels_db": [float(x) if np.isfinite(x) else "-infinity" for x in levels],
            "grid_spacing_hz": 0.25,
            "peaks": peaks,
            "pole_cells": cells,
        },
    }


def crop_diagnostics(path: Path, version: str, poles: list[float]) -> dict[str, Any]:
    """Decode exact central arrays without another writer, resampler or gain change."""
    from klattwerk_analysis import estimate_formants
    from klattwerk_analysis.formants import _evidence_spectrum

    rate = {"raw": 48000, "normalized": TARGET_SAMPLE_RATE}[version]
    start, stop = round(0.2 * rate), rate
    sound = parselmouth.Sound(str(path))
    if (
        sound.n_channels != 1
        or sound.sampling_frequency != rate
        or sound.n_samples != round(1.2 * rate)
    ):
        raise ValueError("Input does not match registered complete mono 1.2-second file")
    crop = np.ascontiguousarray(sound.values[0, start:stop], dtype="<f8")
    checker = asdict(estimate_formants(crop, rate, **CHECKER_CONFIG))
    estimates = [slot["value"] for slot in checker["frequencies"]]
    frequencies, levels = _evidence_spectrum(crop - crop.mean(), rate, f0_hz=None)
    retained = (frequencies >= 50) & (frequencies <= 6500)
    return {
        "input": {
            "path": str(path),
            "wav_sha256": _hash_file(path, "sha256"),
            "crop_sha256": hashlib.sha256(crop.tobytes()).hexdigest(),
            "sample_rate_hz": rate,
            "sample_endpoints": [start, stop],
            "sample_count": len(crop),
            "interval_seconds": [0.2, 1.0],
            "dtype": "<f8",
        },
        "checker": checker,
        "nominal_slot_signed_error_hz": [
            float(value - target) if value is not None and np.isfinite(value) else None
            for value, target in zip(estimates, poles, strict=True)
        ],
        "assignments": ordered_assignments(estimates, poles),
        "spectrum": {
            "frequencies_hz": frequencies.tolist(),
            "levels_db": levels.tolist(),
            "bin_spacing_hz": float(frequencies[1] - frequencies[0]),
            "peaks": peak_diagnostics(frequencies[retained], levels[retained]),
        },
        "qualification": ["unresolved"] * 5,
        "acoustic_identification_uncertainty_hz": None,
        "uncertainty_status": "unavailable",
    }
