"""EGG reference F0 for ``svd-egg`` rows, and the analyzer's score against it.

The shared helper (``egg_f0``) reads the cached 50 kHz EGG on a 10 ms grid; the track
goes into a ``.egg-f0.json`` sidecar beside the row's raw and normalized audio.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import parselmouth

from benchmarks.neural_pitch import Track, nearest_frame_values
from benchmarks.result_payloads import PitchReferencePayload
from benchmarks.validation import csl, egg_f0, svd
from benchmarks.validation.pitch_frame_metrics import (
    GROSS_PITCH_ERROR_THRESHOLD,
    pitch_reference_metrics,
)
from benchmarks.validation.ptdb_tug import _write_bytes_atomic
from vocal_analyzer.engine.pitch import extract_pitch_frame_track

TIME_STEP_S = 0.01


def sidecar_path(audio_path: Path) -> Path:
    """Return the EGG reference-track sidecar path beside a row's audio."""
    return audio_path.with_name(f"{audio_path.stem}.egg-f0.json")


def reference_times(sample_count: int, sample_rate: float) -> np.ndarray:
    """Return the 10 ms grid from one step in to the last whole step before the end."""
    steps = math.floor(sample_count / sample_rate / TIME_STEP_S + 1e-9)
    return np.arange(1, steps) * TIME_STEP_S


def sidecar_payload(reference: egg_f0.EggReference, *, sample_rate_hz: float) -> dict[str, object]:
    """Return the JSON sidecar for one reference track; ambiguous frames are null."""
    return {
        **egg_f0.egg_f0_parameters(),
        "time_step_s": TIME_STEP_S,
        "egg_sample_rate_hz": sample_rate_hz,
        "times_s": [round(float(t), 6) for t in reference.times_s],
        "f0_hz": [None if math.isnan(v) else round(float(v), 4) for v in reference.f0_hz],
    }


def write_reference_sidecar(raw_path: Path) -> None:
    """Derive the EGG reference from the cached EGG unless the stored one has this method."""
    path = sidecar_path(raw_path)
    if path.exists() and json.loads(path.read_text()).get("method") == egg_f0.EGG_F0_METHOD:
        return
    samples, rate = csl.read_csl(svd.egg_path(raw_path).read_bytes())
    reference = egg_f0.egg_reference(
        samples.astype(float) / 32768.0, rate, reference_times(samples.size, rate)
    )
    _write_bytes_atomic(path, json.dumps(sidecar_payload(reference, sample_rate_hz=rate)).encode())


def read_sidecar(path: Path) -> tuple[np.ndarray, np.ndarray]:
    """Return frame times and reference F0 (NaN where ambiguous) from a sidecar."""
    payload = json.loads(path.read_text())
    if payload.get("method") != egg_f0.EGG_F0_METHOD:
        raise ValueError(
            f"{path} was written by {payload.get('method')!r}, not {egg_f0.EGG_F0_METHOD}"
        )
    times = np.asarray(payload["times_s"], dtype=float)
    f0 = np.asarray([math.nan if v is None else v for v in payload["f0_hz"]], dtype=float)
    if times.size != f0.size:
        raise ValueError(f"{path} has {times.size} times and {f0.size} F0 values")
    return times, f0


def copy_sidecars(raw_path: Path, normalized: Path) -> None:
    """Keep the EGG reference and provenance sidecars beside the normalized audio."""
    write_reference_sidecar(raw_path)
    normalized.parent.mkdir(parents=True, exist_ok=True)
    for source, destination in (
        (sidecar_path(raw_path), sidecar_path(normalized)),
        (svd.provenance_path(raw_path), svd.provenance_path(normalized)),
    ):
        destination.write_bytes(source.read_bytes())


def evaluate_reference_pitch(audio_path: Path) -> PitchReferencePayload:
    """Score the analyzer's pitch track on one WAV against its EGG reference sidecar.

    The analyzer track is read at the reference frame times; ambiguous reference frames
    are dropped before the frame metrics are computed and counted as masked.
    """
    times, reference = read_sidecar(sidecar_path(audio_path))
    track = extract_pitch_frame_track(parselmouth.Sound(str(audio_path)), time_step=TIME_STEP_S)
    estimated = nearest_frame_values(Track(track.times_s, track.frequencies_hz), times)
    kept = ~np.isnan(reference)
    if not kept.any():
        raise ValueError(f"Every reference frame is masked for {audio_path}")
    metrics = pitch_reference_metrics(list(reference[kept]), estimated[kept])
    metrics["masked_frames"] = int((~kept).sum())
    return {
        "method": "egg_f0_frame_metrics_v1",
        "time_step_s": TIME_STEP_S,
        "gross_pitch_error_threshold": GROSS_PITCH_ERROR_THRESHOLD,
        "alignment": "nearest_analyzer_frame_to_reference_time",
        "effective_floor_hz": track.effective_floor_hz,
        "effective_ceiling_hz": track.effective_ceiling_hz,
        "metrics": metrics,
    }
