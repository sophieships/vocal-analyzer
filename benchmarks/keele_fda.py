"""Compare the shipped pitch estimator with the KEELE and FDA research-local references."""

from __future__ import annotations

import argparse
import json
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import parselmouth

from benchmarks.reporting import git_metadata, write_json
from benchmarks.validation import egg_f0, pitch_frame_metrics
from benchmarks.validation.keele_fda import (
    CACHE,
    FDA,
    HOP_S,
    KEELE,
    SAMPLE_RATE_HZ,
    FdaRecording,
    Recording,
    fda_on_grid,
    fda_recordings,
    keele_recordings,
)
from benchmarks.validation.reference_tracks import Track, nearest_frame_values
from vocal_analyzer.engine.audio import PREPROCESS_TARGET_HZ, preprocess_audio
from vocal_analyzer.engine.pitch import PitchFrameTrack, extract_pitch_frame_track

HIGH_PASSAGES = ("f2nw0000", "f4nw0000", "f5nw0000")
HIGH_BAND_HZ = (250, 300)
Metrics = dict[str, float | int | None]


@dataclass(frozen=True)
class AlignedRecording:
    recording_id: str
    speaker: str
    sex: str
    times_s: np.ndarray
    reference_hz: np.ndarray
    estimated_hz: np.ndarray


def _pitch_track(speech: np.ndarray) -> PitchFrameTrack:
    raw = parselmouth.Sound(speech, sampling_frequency=SAMPLE_RATE_HZ)
    return extract_pitch_frame_track(preprocess_audio(raw), time_step=HOP_S)


def align(recording: Recording) -> AlignedRecording:
    """Read the shipped 10 ms pitch track at KEELE reference times with analyzer frame support."""
    track = _pitch_track(recording.speech)
    reference = recording.reference
    half_hop = HOP_S / 2 + 1e-9
    covered = (reference.times_s >= track.times_s[0] - half_hop) & (
        reference.times_s <= track.times_s[-1] + half_hop
    )
    times = reference.times_s[covered]
    estimated = nearest_frame_values(Track(track.times_s, track.frequencies_hz), times)
    return AlignedRecording(
        recording.id, recording.speaker, recording.sex, times, reference.hz[covered], estimated
    )


def align_fda(recording: FdaRecording) -> AlignedRecording:
    """Read the FDA reference contour at the shipped pitch track's own frame times."""
    track = _pitch_track(recording.speech)
    return AlignedRecording(
        recording.id,
        recording.speaker,
        recording.sex,
        track.times_s,
        fda_on_grid(recording.segments, track.times_s),
        np.nan_to_num(track.frequencies_hz, nan=0.0),
    )


def score(reference: np.ndarray, estimated: np.ndarray) -> Metrics:
    """Report PTDB metrics and voiced-class precision and recall on an already aligned grid."""
    if reference.shape != estimated.shape:
        raise ValueError("Pitch scoring requires aligned frame grids")
    metrics = pitch_frame_metrics.pitch_reference_metrics(reference.tolist(), estimated)
    mutual = metrics["mutually_voiced_frames"]
    predicted = metrics["estimated_voiced_frames"]
    voiced = metrics["reference_voiced_frames"]
    return {
        **metrics,
        "voiced_precision": round(mutual / predicted, 6) if predicted else None,
        "voiced_recall": round(mutual / voiced, 6) if voiced else None,
    }


def _uncertainty(reference: np.ndarray, estimated: np.ndarray) -> dict[str, dict[str, int]]:
    return {
        label: {
            "frames": int(mask.sum()),
            "estimated_voiced_frames": int((estimated[mask] > 0).sum()),
        }
        for label, mask in (
            ("periodic_egg_only", (reference < 0) & (reference != -1)),
            ("periodic_speech_only", reference == -1),
        )
    }


def compare(rows: list[AlignedRecording], *, keele: bool) -> dict[str, object]:
    """Pool frames after alignment, with KEELE's unmasked scores as a sensitivity check."""
    reference = np.concatenate([row.reference_hz for row in rows])
    estimated = np.concatenate([row.estimated_hz for row in rows])
    keep = reference >= 0
    result: dict[str, object] = {
        "recordings": len(rows),
        "speakers": len({row.speaker for row in rows}),
        "metrics": score(reference[keep], estimated[keep]),
    }
    if keele:
        result["uncertain_as_unvoiced"] = score(np.maximum(reference, 0), estimated)
        result["uncertainty"] = _uncertainty(reference, estimated)
    return result


def _high_band(hz: np.ndarray) -> np.ndarray:
    low, high = HIGH_BAND_HZ
    return (hz >= low) & (hz < high)


def _intervals(times_s: np.ndarray, mask: np.ndarray) -> list[tuple[float, float]]:
    """Return first and last grid centers of each contiguous selected interval."""
    edges = np.flatnonzero(np.diff(mask, prepend=False, append=False)).reshape(-1, 2)
    return [
        (round(float(times_s[start]), 3), round(float(times_s[end - 1]), 3)) for start, end in edges
    ]


def audit_high_passage(recording: Recording, aligned: AlignedRecording) -> dict[str, object]:
    """Check all supplied or raw-EGG high frames for reference disagreement and octave swaps."""
    ref, est, times = aligned.reference_hz, aligned.estimated_hz, aligned.times_s
    egg = egg_f0.egg_reference(recording.egg, SAMPLE_RATE_HZ, times).f0_hz
    ref_high, egg_high = _high_band(ref), _high_band(egg)
    mutual = (ref > 0) & (egg > 0)
    ratio = np.divide(egg, ref, out=np.full(ref.shape, np.nan), where=mutual)
    disagreement = np.abs(ratio - 1) > pitch_frame_metrics.GROSS_PITCH_ERROR_THRESHOLD
    supported = ref_high & mutual & ~disagreement
    high_either = ref_high | egg_high
    ref_halved = high_either & (ratio >= 1.8) & (ratio <= 2.2)
    ref_doubled = high_either & (ratio >= 0.45) & (ratio <= 0.55)
    disagreement_masks = {
        "reference_halving_candidate": ref_halved,
        "reference_doubling_candidate": ref_doubled,
        "other_positive_disagreement": high_either & disagreement & ~ref_halved & ~ref_doubled,
        "supplied_high_egg_unvoiced": ref_high & (egg == 0),
        "supplied_high_egg_ambiguous": ref_high & np.isnan(egg),
        "egg_high_supplied_unvoiced": egg_high & (ref == 0),
        "egg_high_supplied_uncertain": egg_high & (ref < 0),
    }
    native_ref = recording.reference.hz
    return {
        "passage": aligned.recording_id,
        "native_supplied_voiced_mean_hz": float(np.mean(native_ref[native_ref > 0])),
        "native_supplied_high_frames": int(_high_band(native_ref).sum()),
        "full_passage": compare([aligned], keele=True),
        "supplied_high": score(ref[ref_high], est[ref_high]),
        "egg_supported_supplied_high": score(ref[supported], est[supported])
        if supported.any()
        else None,
        "egg_high": score(egg[egg_high], est[egg_high]) if egg_high.any() else None,
        "supplied_high_intervals": len(_intervals(times, ref_high)),
        "egg_high_intervals": len(_intervals(times, egg_high)),
        "audit": {
            name: {"frames": int(mask.sum()), "intervals_s": _intervals(times, mask)}
            for name, mask in disagreement_masks.items()
        },
    }


def _by_sex(aligned: list[AlignedRecording], *, keele: bool) -> dict[str, object]:
    return {
        "all": compare(aligned, keele=keele),
        "female": compare([row for row in aligned if row.sex == "f"], keele=keele),
        "male": compare([row for row in aligned if row.sex == "m"], keele=keele),
    }


def _score_keele(
    recordings: Iterable[Recording],
) -> tuple[dict[str, object], list[dict[str, object]]]:
    aligned = []
    high_passages = []
    for recording in recordings:
        row = align(recording)
        aligned.append(row)
        if recording.id in HIGH_PASSAGES:
            high_passages.append(audit_high_passage(recording, row))
    return _by_sex(aligned, keele=True), high_passages


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=CACHE, help="Directory with both archives.")
    parser.add_argument("--output", type=Path, help="Write aggregate JSON to this path.")
    args = parser.parse_args()
    keele, high_passages = _score_keele(keele_recordings(args.cache))
    fda = _by_sex([align_fda(recording) for recording in fda_recordings(args.cache)], keele=False)
    result = {
        "git": git_metadata(),
        "parselmouth_version": parselmouth.__version__,
        "archive_sha256": {
            archive.spec.key: archive.spec.expected_digest for archive in (KEELE, FDA)
        },
        "hop_s": HOP_S,
        "input_sample_rate_hz": SAMPLE_RATE_HZ,
        "speech_analysis_sample_rate_hz": PREPROCESS_TARGET_HZ,
        "gross_pitch_error_threshold": pitch_frame_metrics.GROSS_PITCH_ERROR_THRESHOLD,
        "high_band_hz": HIGH_BAND_HZ,
        "egg_method": egg_f0.egg_f0_parameters(),
        "keele": keele,
        "fda": fda,
        "high_passages": high_passages,
    }
    if args.output:
        write_json(args.output, result)
    else:
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
