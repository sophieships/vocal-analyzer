"""PTDB-TUG pitch-reference adapter.

The PTDB-TUG anchor uses the official per-file HTTP tree instead of the
multi-gigabyte ZIP bundle. Each selected row downloads one microphone WAV and
its paired laryngograph-derived REF ``.f0`` sidecar; a row whose
``reference_source`` names an ``egg_url`` also downloads the raw laryngograph
(EGG) WAV from the corpus LAR tree.
"""

from __future__ import annotations

import hashlib
import json
import math
import statistics
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import parselmouth

from benchmarks.models import ArchiveSpec, CorpusEntry
from benchmarks.validation.pitch_frame_metrics import (
    GROSS_PITCH_ERROR_THRESHOLD,
    pitch_reference_metrics,
)
from vocal_analyzer.engine.pitch import PitchFrameTrack, extract_pitch_frame_track

PTDB_TUG_BASE_URL = "https://www2.spsc.tugraz.at/databases/PTDB-TUG/SPEECH%20DATA"
PTDB_TUG_LICENSE = "ODbL-1.0"
REFERENCE_TIME_STEP_S = 0.01
# The four whitespace-separated REF columns, in file order.
REFERENCE_COLUMNS = ("f0_hz", "voicing_probability", "rms", "peak_correlation")
REFERENCE_WINDOW_S = 0.032
# How the corpus authors made the REF files. The adapter reads the supplied files
# as they are; the Kaiser beta is the 2011 report's value, and the 2024
# re-extraction paper prints 5 instead.
REFERENCE_EXTRACTION = {
    "highpass": "Kaiser window, 25 Hz cutoff for women, 15 Hz for men",
    "kaiser_beta_assumed": 0.5,
    "kaiser_beta_alternative": 5.0,
    "tracker": "RAPT (Snack/ESPS)",
    "window_s": REFERENCE_WINDOW_S,
    "hop_s": REFERENCE_TIME_STEP_S,
    "source": "Pirker et al. 2011 report; Zhang, Wang and Wang 2024 (JASA 10.1121/10.0034445)",
}
PITCH_REFERENCE_THRESHOLDS: dict[str, dict[str, float]] = {
    "vuv_agreement": {"min": 0.83},
    "gross_pitch_error_rate": {"max": 0.32},
    "fine_pitch_mae_hz": {"max": 8.0},
    "fine_pitch_rmse_hz": {"max": 10.0},
    "fine_pitch_abs_bias_hz": {"max": 5.0},
    "octave_error_rate": {"max": 0.32},
    # Single-utterance bounds with headroom for the probabilistic pitch tracker on
    # sparse low-F0 speech (ptdb-tug-m02-si642, 0.655 vs 0.500 on Praat AC) and
    # short unvoiced spans (arctic-egg-jmk-a0010, 0.174 vs 0.083 on Praat AC).
    "missing_rate": {"max": 0.70},
    "false_voiced_rate": {"max": 0.20},
}


@dataclass(frozen=True)
class PTDBPitchAnchor:
    """One selected PTDB-TUG utterance plus committed REF pitch summary."""

    speaker_id: str
    utterance_id: str
    reference_mean_hz: float
    reference_median_hz: float
    reference_voiced_fraction: float
    reference_sha256: str
    reference_size_bytes: int
    tags: tuple[str, ...]


def speaker_partition(speaker_id: str) -> str:
    """Return the official PTDB-TUG speaker partition for a speaker id."""
    if speaker_id.startswith("F"):
        return "FEMALE"
    if speaker_id.startswith("M"):
        return "MALE"
    raise ValueError(f"Unsupported PTDB-TUG speaker id: {speaker_id}")


def audio_source_name(speaker_id: str, utterance_id: str) -> str:
    """Return the official PTDB-TUG microphone WAV filename."""
    return f"mic_{speaker_id}_{utterance_id}.wav"


def reference_source_name(speaker_id: str, utterance_id: str) -> str:
    """Return the official PTDB-TUG REF F0 filename."""
    return f"ref_{speaker_id}_{utterance_id}.f0"


def egg_source_name(speaker_id: str, utterance_id: str) -> str:
    """Return the official PTDB-TUG laryngograph WAV filename."""
    return f"lar_{speaker_id}_{utterance_id}.wav"


def egg_url(speaker_id: str, utterance_id: str) -> str:
    """Return the official per-file raw laryngograph (EGG) WAV URL."""
    filename = urllib.parse.quote(egg_source_name(speaker_id, utterance_id))
    return f"{PTDB_TUG_BASE_URL}/{speaker_partition(speaker_id)}/LAR/{speaker_id}/{filename}"


def audio_url(speaker_id: str, utterance_id: str) -> str:
    """Return the official per-file microphone WAV URL."""
    filename = urllib.parse.quote(audio_source_name(speaker_id, utterance_id))
    return f"{PTDB_TUG_BASE_URL}/{speaker_partition(speaker_id)}/MIC/{speaker_id}/{filename}"


def reference_url(speaker_id: str, utterance_id: str) -> str:
    """Return the official per-file laryngograph-derived REF F0 URL."""
    filename = urllib.parse.quote(reference_source_name(speaker_id, utterance_id))
    return f"{PTDB_TUG_BASE_URL}/{speaker_partition(speaker_id)}/REF/{speaker_id}/{filename}"


def utterance_from_source_name(source_name: str, speaker_id: str) -> str:
    """Extract the utterance id from ``mic_<speaker>_<utterance>.wav``."""
    prefix = f"mic_{speaker_id}_"
    if not source_name.startswith(prefix) or not source_name.endswith(".wav"):
        raise ValueError(
            f"PTDB-TUG source_name for {speaker_id} must look like "
            f"{prefix}<utterance>.wav; got {source_name!r}"
        )
    return source_name.removeprefix(prefix).removesuffix(".wav")


def reference_sidecar_path(audio_path: Path) -> Path:
    """Return the local REF F0 sidecar path for a downloaded MIC WAV."""
    return audio_path.with_name(f"{audio_path.stem}.ref.f0")


def egg_sidecar_path(audio_path: Path) -> Path:
    """Return the local raw EGG sidecar path for a downloaded MIC WAV."""
    return audio_path.with_name(f"{audio_path.stem}.lar.wav")


def wants_egg(entry: CorpusEntry) -> bool:
    """Return whether the entry asks for the raw EGG sidecar."""
    return isinstance(entry.reference_source, dict) and "egg_url" in entry.reference_source


def provenance_path(audio_path: Path) -> Path:
    """Return the local provenance sidecar path for a downloaded PTDB entry."""
    return audio_path.with_suffix(f"{audio_path.suffix}.ptdb-tug.provenance.json")


def is_entry_materialized(audio_path: Path) -> bool:
    """Return whether MIC WAV, REF F0, and provenance sidecars are present.

    Provenance is written last, after any requested EGG sidecar, so its presence
    means the row finished downloading.
    """
    return (
        audio_path.exists()
        and reference_sidecar_path(audio_path).exists()
        and provenance_path(audio_path).exists()
    )


def parse_reference_frames(text: str) -> np.ndarray:
    """Parse every PTDB-TUG REF frame into a ``(frames, 4)`` array of ``REFERENCE_COLUMNS``.

    A non-finite F0 reads as unvoiced (0); a missing auxiliary column reads as NaN.
    """
    rows: list[list[float]] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        tokens = line.split()
        if not tokens:
            continue
        try:
            values = [float(token) for token in tokens[: len(REFERENCE_COLUMNS)]]
        except ValueError as exc:
            raise ValueError(
                f"Malformed PTDB-TUG REF F0 value on line {line_number}: {line.strip()!r}"
            ) from exc
        values += [math.nan] * (len(REFERENCE_COLUMNS) - len(values))
        if not math.isfinite(values[0]):
            values[0] = 0.0
        rows.append(values)
    frames = np.asarray(rows, dtype=float).reshape(-1, len(REFERENCE_COLUMNS))
    if not (frames[:, 0] > 0.0).any():
        raise ValueError("PTDB-TUG REF F0 file contains no voiced frames")
    return frames


def parse_reference_f0(text: str) -> list[float]:
    """Parse voiced F0 values from a PTDB-TUG REF ``.f0`` file.

    PTDB-TUG stores one frame per line. Zero and negative values mark unvoiced
    frames and are excluded from pitch-summary expected values.
    """
    f0 = parse_reference_frames(text)[:, 0]
    return [float(value) for value in f0[f0 > 0.0]]


def parse_reference_track(text: str) -> list[float]:
    """Parse every PTDB-TUG REF frame, preserving unvoiced zeros."""
    return [float(value) for value in parse_reference_frames(text)[:, 0]]


def reference_pitch_values(text: str) -> dict[str, dict[str, float]]:
    """Return analyzer-shaped expected pitch values from REF F0 text."""
    voiced = parse_reference_f0(text)
    total_frames = sum(1 for line in text.splitlines() if line.strip())
    return {
        "pitch": {
            "mean": sum(voiced) / len(voiced),
            "median": statistics.median(voiced),
            "percentage_voiced": len(voiced) / total_frames,
        }
    }


def expected_values(anchor: PTDBPitchAnchor) -> dict[str, dict[str, float]]:
    """Return committed expected values for one selected PTDB-TUG anchor."""
    return {
        "pitch": {
            "mean": anchor.reference_mean_hz,
            "median": anchor.reference_median_hz,
        }
    }


def reference_source(anchor: PTDBPitchAnchor) -> dict[str, object]:
    """Return manifest provenance for one PTDB-TUG expected-value row."""
    return {
        "kind": "laryngograph_f0_track",
        "corpus": "PTDB-TUG",
        "license_spdx": PTDB_TUG_LICENSE,
        "publication": (
            "Pirker, Wohlmayr, Petrik, and Pernkopf (2011), "
            "A Pitch Tracking Corpus with Evaluation on Multipitch Tracking Scenario"
        ),
        "audio_url": audio_url(anchor.speaker_id, anchor.utterance_id),
        "reference_url": reference_url(anchor.speaker_id, anchor.utterance_id),
        "reference_sha256": anchor.reference_sha256,
        "reference_size_bytes": anchor.reference_size_bytes,
        "reference_voiced_fraction": anchor.reference_voiced_fraction,
        "frame_metric_thresholds": PITCH_REFERENCE_THRESHOLDS,
        "expected_values_method": (
            "mean/median over positive REF F0 frames; REF voiced fraction is "
            "recorded as descriptive provenance only"
        ),
        "frame_metrics_method": (
            "Analyzer pitch is sampled at the REF 10 ms cadence, center-aligned "
            "to the REF frame count, and compared against positive REF F0 frames."
        ),
        "validation_boundary": (
            "External acoustic pitch reference only; not a perceptual validation claim."
        ),
    }


@dataclass(frozen=True)
class AlignedReferenceFrames:
    """REF frames and the analyzer track for one row, center-trimmed to the same length.

    ``reference`` holds the ``REFERENCE_COLUMNS``; ``first_reference_frame`` is the
    index in the REF file of its first row, so REF frame times can be recovered.
    """

    reference: np.ndarray
    estimated_hz: np.ndarray
    first_reference_frame: int
    track: PitchFrameTrack


def aligned_reference_frames(audio_path: Path) -> AlignedReferenceFrames:
    """Run the analyzer pitch track on one materialized row and align it to its REF frames."""
    ref_path = reference_sidecar_path(audio_path)
    if not ref_path.exists():
        raise FileNotFoundError(f"PTDB-TUG REF sidecar not found: {ref_path}")
    track = extract_pitch_frame_track(
        parselmouth.Sound(str(audio_path)),
        time_step=REFERENCE_TIME_STEP_S,
    )
    reference = parse_reference_frames(ref_path.read_text())
    estimated = np.asarray(track.frequencies_hz, dtype=float)
    target = min(len(estimated), len(reference))
    if target == 0:
        raise ValueError("Cannot align empty PTDB-TUG pitch tracks")
    ref_start = (len(reference) - target) // 2
    est_start = (len(estimated) - target) // 2
    return AlignedReferenceFrames(
        reference=reference[ref_start : ref_start + target],
        estimated_hz=estimated[est_start : est_start + target],
        first_reference_frame=ref_start,
        track=track,
    )


def evaluate_reference_pitch(audio_path: Path) -> dict[str, object]:
    """Compute frame-level PTDB-TUG REF metrics for one materialized row."""
    frames = aligned_reference_frames(audio_path)
    metrics = pitch_reference_metrics(list(frames.reference[:, 0]), frames.estimated_hz)
    return {
        "method": "ptdb_tug_ref_frame_metrics_v1",
        "time_step_s": REFERENCE_TIME_STEP_S,
        "gross_pitch_error_threshold": GROSS_PITCH_ERROR_THRESHOLD,
        "alignment": "center_trim_to_shorter_track",
        "effective_floor_hz": frames.track.effective_floor_hz,
        "effective_ceiling_hz": frames.track.effective_ceiling_hz,
        "metrics": metrics,
    }


def _hash_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _fetch_bytes(url: str) -> tuple[bytes, str, dict[str, object]]:
    request = urllib.request.Request(url, headers={"User-Agent": "vocal-analyzer-benchmarks"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = response.read()
            response_url = response.geturl() if hasattr(response, "geturl") else url
            headers = {
                "content_type": response.headers.get("Content-Type"),
                "content_length": response.headers.get("Content-Length"),
                "etag": response.headers.get("ETag"),
                "last_modified": response.headers.get("Last-Modified"),
            }
    except (TimeoutError, urllib.error.URLError) as exc:
        raise RuntimeError(f"Failed to fetch PTDB-TUG payload from {url}: {exc}") from exc
    return payload, response_url, headers


def _verify_reference_identity(entry: CorpusEntry, payload: bytes) -> None:
    reference_source = entry.reference_source
    if not isinstance(reference_source, dict):
        raise ValueError(f"PTDB-TUG entry {entry.entry_id} is missing reference_source")
    expected_sha256 = reference_source.get("reference_sha256")
    expected_size = reference_source.get("reference_size_bytes")
    if not isinstance(expected_sha256, str) or not expected_sha256:
        raise ValueError(f"PTDB-TUG entry {entry.entry_id} is missing reference_sha256")
    if not isinstance(expected_size, int) or expected_size <= 0:
        raise ValueError(f"PTDB-TUG entry {entry.entry_id} is missing reference_size_bytes")

    actual_sha256 = _hash_bytes(payload)
    actual_size = len(payload)
    if actual_sha256 != expected_sha256 or actual_size != expected_size:
        raise ValueError(
            f"PTDB-TUG REF identity mismatch for {entry.entry_id}: "
            f"expected sha256={expected_sha256} size={expected_size}, "
            f"got sha256={actual_sha256} size={actual_size}"
        )


def _write_bytes_atomic(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        delete=False,
        dir=path.parent,
        prefix=f"{path.name}.",
        suffix=".tmp",
    ) as handle:
        temporary_path = Path(handle.name)
        try:
            handle.write(payload)
        except Exception:
            temporary_path.unlink(missing_ok=True)
            raise
    try:
        temporary_path.replace(path)
    except OSError:
        temporary_path.unlink(missing_ok=True)
        raise


def materialize_entry(
    spec: ArchiveSpec,
    entry: CorpusEntry,
    destination: Path,
    *,
    force: bool = False,
) -> None:
    """Download one PTDB-TUG MIC WAV, its REF F0 sidecar and, when requested, its EGG WAV."""
    if is_entry_materialized(destination) and not force:
        return

    utterance_id = utterance_from_source_name(entry.source_name, entry.speaker_id)
    mic_url = audio_url(entry.speaker_id, utterance_id)
    ref_url = reference_url(entry.speaker_id, utterance_id)
    ref_path = reference_sidecar_path(destination)

    mic_payload, mic_response_url, mic_headers = _fetch_bytes(mic_url)
    ref_payload, ref_response_url, ref_headers = _fetch_bytes(ref_url)
    # Parse before publishing either file so malformed REF data cannot leave a
    # half-materialized entry in the cache.
    _verify_reference_identity(entry, ref_payload)
    reference_pitch_values(ref_payload.decode("utf-8"))

    lar_url = egg_url(entry.speaker_id, utterance_id)
    egg = _fetch_bytes(lar_url) if wants_egg(entry) else None
    provenance: dict[str, object] = {
        "source_type": spec.format,
        "archive_key": spec.key,
        "base_url": spec.url,
        "dataset": entry.dataset,
        "entry_id": entry.entry_id,
        "speaker_id": entry.speaker_id,
        "source_name": entry.source_name,
        "reference_name": reference_source_name(entry.speaker_id, utterance_id),
        "downloaded_at": datetime.now(UTC).isoformat(),
        "license_spdx": spec.license_spdx,
        "audio": {
            "requested_url": mic_url,
            "response_url": mic_response_url,
            **mic_headers,
            "sha256": _hash_bytes(mic_payload),
            "size_bytes": len(mic_payload),
        },
        "reference": {
            "requested_url": ref_url,
            "response_url": ref_response_url,
            **ref_headers,
            "sha256": _hash_bytes(ref_payload),
            "size_bytes": len(ref_payload),
        },
    }

    try:
        _write_bytes_atomic(destination, mic_payload)
        _write_bytes_atomic(ref_path, ref_payload)
        if egg is not None:
            egg_payload, egg_response_url, egg_headers = egg
            _write_bytes_atomic(egg_sidecar_path(destination), egg_payload)
            provenance["egg"] = {
                "requested_url": lar_url,
                "response_url": egg_response_url,
                **egg_headers,
                "sha256": _hash_bytes(egg_payload),
                "size_bytes": len(egg_payload),
            }
        payload = json.dumps(provenance, indent=2, sort_keys=True) + "\n"
        _write_bytes_atomic(provenance_path(destination), payload.encode("utf-8"))
    except Exception:
        destination.unlink(missing_ok=True)
        ref_path.unlink(missing_ok=True)
        egg_sidecar_path(destination).unlink(missing_ok=True)
        provenance_path(destination).unlink(missing_ok=True)
        raise
