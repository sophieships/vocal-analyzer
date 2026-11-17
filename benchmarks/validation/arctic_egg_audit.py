"""Per-speaker summaries of the ARCTIC EGG derivation (``arctic_egg_derive``)."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from benchmarks.validation.arctic_egg import decode_track
from benchmarks.validation.ptdb_tug import GROSS_PITCH_ERROR_THRESHOLD

ANALYZER_METRICS = (
    "vuv_agreement",
    "gross_pitch_error_rate",
    "octave_error_rate",
    "fine_pitch_bias_hz",
    "fine_pitch_mae_hz",
    "missing_rate",
    "false_voiced_rate",
)
PITCHMARK_AGREEMENT_CENTS = 50.0
PITCHMARK_OFFSET_WINDOW_S = 0.001


def spread(values: Sequence[float]) -> dict[str, float | int]:
    """Return n, median, quartiles and range of ``values``."""
    array = np.asarray(values, dtype=float)
    if array.size == 0:
        return {"n": 0}
    p25, median, p75 = np.percentile(array, [25, 50, 75])
    return {
        "n": int(array.size),
        "median": round(float(median), 6),
        "p25": round(float(p25), 6),
        "p75": round(float(p75), 6),
        "min": round(float(array.min()), 6),
        "max": round(float(array.max()), 6),
    }


def pitchmark_agreement(
    pitchmark_f0_hz: np.ndarray,
    reference_f0_hz: np.ndarray,
) -> dict[str, float | int]:
    """Score pitchmark-derived F0 against the voiced EGG reference frames."""
    frames = int(reference_f0_hz.size)
    if frames == 0:
        return {"frames": 0}
    marked = pitchmark_f0_hz > 0.0
    ratio = np.where(marked, pitchmark_f0_hz, np.nan) / reference_f0_hz
    cents = np.abs(1200.0 * np.log2(ratio))
    within_gross = marked & (np.abs(ratio - 1.0) <= GROSS_PITCH_ERROR_THRESHOLD)
    octave = marked & (((ratio >= 1.8) & (ratio <= 2.2)) | ((ratio >= 0.45) & (ratio <= 0.55)))
    return {
        "frames": frames,
        "no_pitchmark_cycle_rate": round(float(np.mean(~marked)), 6),
        "within_20_percent_rate": round(float(np.mean(within_gross)), 6),
        "within_50_cents_rate": round(
            float(np.mean(marked & (cents <= PITCHMARK_AGREEMENT_CENTS))), 6
        ),
        "octave_error_rate": round(float(np.mean(octave)), 6),
        "median_abs_cents": round(float(np.nanmedian(cents)), 3) if marked.any() else 0.0,
    }


def offset_summary(offsets_s: np.ndarray) -> dict[str, float | int]:
    """Summarize nearest-pitchmark minus EGG-closure offsets."""
    if offsets_s.size == 0:
        return {"closures": 0}
    median = float(np.median(offsets_s))
    p25, p75 = np.percentile(offsets_s, [25, 75])
    return {
        "closures": int(offsets_s.size),
        "median_ms": round(median * 1000, 3),
        "p25_ms": round(float(p25) * 1000, 3),
        "p75_ms": round(float(p75) * 1000, 3),
        "within_1ms_of_closure_rate": round(
            float(np.mean(np.abs(offsets_s) <= PITCHMARK_OFFSET_WINDOW_S)), 6
        ),
        "within_1ms_of_median_rate": round(
            float(np.mean(np.abs(offsets_s - median) <= PITCHMARK_OFFSET_WINDOW_S)), 6
        ),
    }


def speaker_summary(speaker: dict[str, object], rows: Sequence[dict]) -> dict[str, object]:
    """Aggregate one speaker's per-utterance derivation rows."""
    tracks = [decode_track(row["f0_hz"]) for row in rows]
    frames = sum(track.size for track in tracks)
    masked = sum(int(np.isnan(track).sum()) for track in tracks)
    voiced = sum(int((track > 0).sum()) for track in tracks)
    mutual = np.array([row["analyzer"]["mutually_voiced_frames"] for row in rows], dtype=float)
    gross = np.array([row["analyzer"]["gross_pitch_error_rate"] for row in rows], dtype=float)
    per_utterance_pitchmarks = [
        pitchmark_agreement(
            np.asarray(row["pitchmark_f0_hz"]), np.asarray(row["reference_voiced_f0_hz"])
        )
        for row in rows
    ]
    return {
        **speaker,
        "channels": {
            "speech_channel_counts": {
                str(channel): sum(1 for row in rows if row["speech_channel"] == channel)
                for channel in (0, 1)
            },
            "alignment_correlation": spread([row["alignment_correlation"] for row in rows]),
            "other_channel_correlation": spread(
                [abs(row["other_channel_correlation"]) for row in rows]
            ),
            "alignment_lag_s": spread([row["alignment_lag_s"] for row in rows]),
            "acoustic_delay_s": spread(
                [row["acoustic_delay_s"] for row in rows if row["acoustic_delay_s"] is not None]
            ),
        },
        "reference": {
            "utterances": len(rows),
            "frames": frames,
            "masked_fraction": round(masked / frames, 6) if frames else 0.0,
            "voiced_fraction_of_scored": round(voiced / (frames - masked), 6)
            if frames > masked
            else 0.0,
            "voiced_f0_hz": spread(np.concatenate([track[track > 0] for track in tracks]).tolist()),
        },
        "analyzer": {
            "per_utterance": {
                metric: spread([row["analyzer"][metric] for row in rows])
                for metric in ANALYZER_METRICS
            },
            "pooled_gross_pitch_error_rate": round(float((gross * mutual).sum() / mutual.sum()), 6)
            if mutual.sum()
            else None,
        },
        "pitchmarks": {
            "pooled": pitchmark_agreement(
                np.concatenate([np.asarray(row["pitchmark_f0_hz"]) for row in rows]),
                np.concatenate([np.asarray(row["reference_voiced_f0_hz"]) for row in rows]),
            ),
            "per_utterance_within_20_percent_rate": spread(
                [p["within_20_percent_rate"] for p in per_utterance_pitchmarks if p["frames"]]
            ),
            "closure_offsets": offset_summary(
                np.concatenate([np.asarray(row["pitchmark_offsets_s"]) for row in rows])
            ),
        },
    }
