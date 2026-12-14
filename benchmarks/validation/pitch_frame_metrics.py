"""Frame-level pitch metrics against a reference F0 track.

Voiced/unvoiced agreement, 20 % gross pitch error, octave error, missing and
false-voiced rates, and fine bias, MAE and RMSE on the frames without gross error.
The PTDB-TUG gold-standard rows, the PTDB-TUG expansion study and the neural pitch
evaluation all score with these.
"""

from __future__ import annotations

import numpy as np

GROSS_PITCH_ERROR_THRESHOLD = 0.20


def center_align(
    estimated: np.ndarray,
    reference: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Align REF and analyzer tracks by center-trimming the longer vector."""
    target = min(len(estimated), len(reference))
    if target == 0:
        raise ValueError("Cannot align empty PTDB-TUG pitch tracks")

    def trim(values: np.ndarray) -> np.ndarray:
        extra = len(values) - target
        start = extra // 2
        return values[start : start + target]

    return trim(estimated), trim(reference)


def pitch_errors(reference: np.ndarray, estimated: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Gross and octave error masks for aligned, mutually voiced frames."""
    gross = np.abs(estimated - reference) / reference > GROSS_PITCH_ERROR_THRESHOLD
    ratio = estimated / reference
    octave = ((ratio >= 1.8) & (ratio <= 2.2)) | ((ratio >= 0.45) & (ratio <= 0.55))
    return gross, octave


def pitch_reference_metrics(
    reference_values: list[float],
    estimated_values: np.ndarray,
) -> dict[str, float | int]:
    """Return frame-level REF-vs-analyzer pitch evaluation metrics."""
    estimated, reference = center_align(
        np.asarray(estimated_values, dtype=float),
        np.asarray(reference_values, dtype=float),
    )
    ref_voiced = np.isfinite(reference) & (reference > 0.0)
    est_voiced = np.isfinite(estimated) & (estimated > 0.0)
    mutually_voiced = ref_voiced & est_voiced
    total_frames = int(reference.size)
    ref_voiced_count = int(ref_voiced.sum())
    est_voiced_count = int(est_voiced.sum())
    missing_count = int((ref_voiced & ~est_voiced).sum())
    false_voiced_count = int((~ref_voiced & est_voiced).sum())
    unvoiced_count = int((~ref_voiced).sum())

    metrics: dict[str, float | int] = {
        "frame_count": total_frames,
        "reference_voiced_frames": ref_voiced_count,
        "estimated_voiced_frames": est_voiced_count,
        "mutually_voiced_frames": int(mutually_voiced.sum()),
        "vuv_agreement": round(float(np.mean(ref_voiced == est_voiced)), 6),
        "missing_rate": round(
            missing_count / ref_voiced_count if ref_voiced_count else 0.0,
            6,
        ),
        "false_voiced_rate": round(
            false_voiced_count / unvoiced_count if unvoiced_count else 0.0,
            6,
        ),
    }
    if not mutually_voiced.any():
        metrics.update(
            {
                "gross_pitch_error_rate": 1.0,
                "fine_pitch_bias_hz": 0.0,
                "fine_pitch_abs_bias_hz": 0.0,
                "fine_pitch_mae_hz": 0.0,
                "fine_pitch_rmse_hz": 0.0,
                "octave_error_rate": 0.0,
            }
        )
        return metrics

    error = estimated[mutually_voiced] - reference[mutually_voiced]
    gross, octave = pitch_errors(reference[mutually_voiced], estimated[mutually_voiced])
    fine_error = error[~gross]
    metrics["gross_pitch_error_rate"] = round(float(np.mean(gross)), 6)
    metrics["octave_error_rate"] = round(float(np.mean(octave)), 6)
    if fine_error.size:
        bias = float(np.mean(fine_error))
        metrics["fine_pitch_bias_hz"] = round(bias, 6)
        metrics["fine_pitch_abs_bias_hz"] = round(abs(bias), 6)
        metrics["fine_pitch_mae_hz"] = round(float(np.mean(np.abs(fine_error))), 6)
        metrics["fine_pitch_rmse_hz"] = round(
            float(np.sqrt(np.mean(fine_error * fine_error))),
            6,
        )
    else:
        metrics.update(
            {
                "fine_pitch_bias_hz": 0.0,
                "fine_pitch_abs_bias_hz": 0.0,
                "fine_pitch_mae_hz": 0.0,
                "fine_pitch_rmse_hz": 0.0,
            }
        )
    return metrics
