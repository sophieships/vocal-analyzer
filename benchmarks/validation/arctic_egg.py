"""CMU ARCTIC rows scored against an EGG reference from the WAVEGG originals.

The audio is the 0.95 release WAV the public-seed rows already analyze. The
reference comes from the 32 kHz stereo originals Festvox hosts for bdl, jmk
and slt (speech on one channel, EGG on the other): ``arctic_egg_derive``
aligns each original to its 0.95 WAV, derives the masked EGG F0 track on a
10 ms grid of the 0.95 timeline and writes ``arctic_egg_reference_v1.json``.
The committed tracks let the rows run from an empty cache with only the 0.95
archives.
"""

from __future__ import annotations

import json
import statistics
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import numpy as np
import parselmouth

from benchmarks.result_payloads import PitchReferencePayload
from benchmarks.validation.ptdb_tug import (
    GROSS_PITCH_ERROR_THRESHOLD,
    PITCH_REFERENCE_THRESHOLDS,
    pitch_reference_metrics,
)
from vocal_analyzer.engine.pitch import extract_pitch_frame_track

ARCTIC_EGG_SPEAKERS: tuple[str, ...] = ("bdl", "jmk", "slt")
ARCTIC_EGG_SPEAKER_SEX: dict[str, str] = {"bdl": "male", "jmk": "male", "slt": "female"}
# The first four are the public-seed continuity utterances.
ARCTIC_EGG_UTTERANCES: tuple[str, ...] = (
    "arctic_a0001",
    "arctic_a0010",
    "arctic_a0030",
    "arctic_a0050",
    "arctic_a0100",
    "arctic_a0200",
    "arctic_a0300",
    "arctic_a0400",
    "arctic_b0100",
    "arctic_b0200",
)
REFERENCE_PATH = Path(__file__).with_name("arctic_egg_reference_v1.json")
REFERENCE_KIND = "egg_f0_track"
FRAME_STEP_S = 0.01
WAVEGG_BASE_URL = "http://festvox.org/cmu_arctic/cmu_arctic/orig"


def reference_key(speaker_id: str, utterance_id: str) -> str:
    """Return the key of one utterance in the committed reference file."""
    return f"{speaker_id}/{utterance_id}"


def frame_times(duration_s: float) -> np.ndarray:
    """Return the 10 ms reference grid for a 0.95 WAV of ``duration_s`` seconds."""
    count = int(np.floor(duration_s / FRAME_STEP_S)) + 1
    return np.arange(count) * FRAME_STEP_S


def decode_track(values: list[float | None]) -> np.ndarray:
    """Decode a stored track: numbers are F0 or 0 (unvoiced), ``None`` is masked."""
    return np.array([np.nan if value is None else float(value) for value in values])


def encode_track(track: np.ndarray) -> list[float | None]:
    """Encode a reference track for JSON, rounding F0 to 0.01 Hz."""
    return [None if not np.isfinite(value) else round(float(value), 2) for value in track]


@cache
def load_reference() -> dict[str, object]:
    """Read the committed reference file."""
    payload = json.loads(REFERENCE_PATH.read_text())
    if not isinstance(payload, dict):
        raise ValueError(f"{REFERENCE_PATH} must contain a JSON object")
    return payload


def _utterance(key: str) -> dict[str, object]:
    utterances = load_reference()["utterances"]
    if not isinstance(utterances, dict) or key not in utterances:
        raise KeyError(f"{REFERENCE_PATH.name} has no reference for {key}")
    record = utterances[key]
    if not isinstance(record, dict):
        raise ValueError(f"{REFERENCE_PATH.name} entry {key} must be an object")
    return record


def reference_track(key: str) -> np.ndarray:
    """Return the decoded reference track for one utterance key."""
    values = _utterance(key)["f0_hz"]
    if not isinstance(values, list):
        raise ValueError(f"{REFERENCE_PATH.name} entry {key} has no f0_hz list")
    return decode_track(values)


@dataclass(frozen=True)
class ArcticEggAnchor:
    """One ARCTIC utterance with a committed EGG reference track."""

    speaker_id: str
    utterance_id: str

    @property
    def key(self) -> str:
        return reference_key(self.speaker_id, self.utterance_id)

    @property
    def entry_id(self) -> str:
        return f"arctic-egg-{self.speaker_id}-{self.utterance_id.removeprefix('arctic_')}"

    @property
    def source_name(self) -> str:
        return f"{self.utterance_id}.wav"


ANCHORS: tuple[ArcticEggAnchor, ...] = tuple(
    ArcticEggAnchor(speaker, utterance)
    for speaker in ARCTIC_EGG_SPEAKERS
    for utterance in ARCTIC_EGG_UTTERANCES
)


def expected_values(anchor: ArcticEggAnchor) -> dict[str, dict[str, float]]:
    """Return mean and median over the voiced reference frames."""
    track = reference_track(anchor.key)
    voiced = track[np.isfinite(track) & (track > 0.0)]
    return {
        "pitch": {
            "mean": round(float(np.mean(voiced)), 3),
            "median": round(float(statistics.median(voiced.tolist())), 3),
        }
    }


def reference_source(anchor: ArcticEggAnchor) -> dict[str, object]:
    """Return manifest provenance for one ARCTIC EGG row."""
    record = _utterance(anchor.key)
    speakers = load_reference()["speakers"]
    speaker = speakers[anchor.speaker_id] if isinstance(speakers, dict) else None
    track = reference_track(anchor.key)
    scored = np.isfinite(track)
    return {
        "kind": REFERENCE_KIND,
        "corpus": "CMU ARCTIC WAVEGG originals",
        "license_spdx": "LicenseRef-CMU-ARCTIC",
        "publication": (
            "Kominek and Black (2004), The CMU Arctic speech databases, "
            "5th ISCA Speech Synthesis Workshop"
        ),
        "audio_release": "cmu_us_arctic 0.95 (same WAV as the public-seed rows)",
        "reference_url": f"{WAVEGG_BASE_URL}/cmu_us_{anchor.speaker_id}_arctic-WAVEGG.zip",
        "reference_file": f"benchmarks/validation/{REFERENCE_PATH.name}",
        "reference_key": anchor.key,
        "original_sha256": record.get("original_sha256"),
        "alignment_lag_s": record.get("alignment_lag_s"),
        "alignment_correlation": record.get("alignment_correlation"),
        "acoustic_delay_s": speaker.get("acoustic_delay_s") if isinstance(speaker, dict) else None,
        "reference_frames": int(track.size),
        "reference_masked_fraction": round(float(np.mean(~scored)), 6),
        "reference_voiced_fraction": round(float(np.mean(track[scored] > 0.0)), 6),
        "frame_metric_thresholds": PITCH_REFERENCE_THRESHOLDS,
        "expected_values_method": "mean/median over voiced, unmasked EGG reference frames",
        "frame_metrics_method": (
            "Analyzer pitch at a 10 ms step is read at each reference frame time "
            "(nearest frame within 5 ms, else unvoiced); masked reference frames "
            "are dropped before scoring."
        ),
        "validation_boundary": (
            "Instrumental F0 reference for acoustic pitch extraction only; "
            "not a perceptual validation claim."
        ),
    }


def score_track(reference: np.ndarray, estimated: np.ndarray) -> dict[str, float | int]:
    """Score an estimated track against a reference on the same grid, masked frames dropped."""
    if reference.shape != estimated.shape:
        raise ValueError("reference and estimated tracks must share one frame grid")
    scored = np.isfinite(reference)
    metrics = pitch_reference_metrics(reference[scored].tolist(), estimated[scored])
    metrics["masked_frames"] = int((~scored).sum())
    return metrics


def evaluate_reference_pitch(audio_path: Path, source: dict[str, object]) -> PitchReferencePayload:
    """Compute frame-level metrics for one ARCTIC EGG row."""
    # neural_pitch imports the suite manifests, and the gold-standard manifest imports this module.
    from benchmarks.neural_pitch import Track, nearest_frame_values

    key = source.get("reference_key")
    if not isinstance(key, str):
        raise ValueError(f"ARCTIC EGG reference_source for {audio_path} has no reference_key")
    reference = reference_track(key)
    sound = parselmouth.Sound(str(audio_path))
    track = extract_pitch_frame_track(sound, time_step=FRAME_STEP_S)
    grid = np.arange(reference.size) * FRAME_STEP_S
    estimated = nearest_frame_values(Track(track.times_s, track.frequencies_hz), grid)
    return {
        "method": "arctic_egg_frame_metrics_v1",
        "time_step_s": FRAME_STEP_S,
        "gross_pitch_error_threshold": GROSS_PITCH_ERROR_THRESHOLD,
        "alignment": "reference grid in 0.95 WAV time; analyzer frame nearest each grid time",
        "effective_floor_hz": track.effective_floor_hz,
        "effective_ceiling_hz": track.effective_ceiling_hz,
        "metrics": score_track(reference, estimated),
    }
