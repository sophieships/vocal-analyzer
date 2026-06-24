"""PTDB-TUG pitch-reference adapter.

The PTDB-TUG anchor uses the official per-file HTTP tree instead of the
multi-gigabyte ZIP bundle. Each selected row downloads one microphone WAV and
its paired laryngograph-derived REF ``.f0`` sidecar.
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
from vocal_analyzer.engine.pitch import extract_pitch_frame_track

PTDB_TUG_BASE_URL = "https://www2.spsc.tugraz.at/databases/PTDB-TUG/SPEECH%20DATA"
PTDB_TUG_LICENSE = "ODbL-1.0"
REFERENCE_TIME_STEP_S = 0.01
GROSS_PITCH_ERROR_THRESHOLD = 0.20
PITCH_REFERENCE_THRESHOLDS: dict[str, dict[str, float]] = {
    "vuv_agreement": {"min": 0.83},
    "gross_pitch_error_rate": {"max": 0.32},
    "fine_pitch_mae_hz": {"max": 8.0},
    "fine_pitch_rmse_hz": {"max": 10.0},
    "fine_pitch_abs_bias_hz": {"max": 5.0},
    "octave_error_rate": {"max": 0.32},
    "missing_rate": {"max": 0.55},
    "false_voiced_rate": {"max": 0.15},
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


def provenance_path(audio_path: Path) -> Path:
    """Return the local provenance sidecar path for a downloaded PTDB entry."""
    return audio_path.with_suffix(f"{audio_path.suffix}.ptdb-tug.provenance.json")


def is_entry_materialized(audio_path: Path) -> bool:
    """Return whether MIC WAV, REF F0, and provenance sidecars are present."""
    return (
        audio_path.exists()
        and reference_sidecar_path(audio_path).exists()
        and provenance_path(audio_path).exists()
    )


def parse_reference_f0(text: str) -> list[float]:
    """Parse voiced F0 values from a PTDB-TUG REF ``.f0`` file.

    PTDB-TUG stores one frame per line. Zero and negative values mark unvoiced
    frames and are excluded from pitch-summary expected values.
    """
    voiced: list[float] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        token = stripped.split()[0]
        try:
            value = float(token)
        except ValueError as exc:
            raise ValueError(
                f"Malformed PTDB-TUG REF F0 value on line {line_number}: {token!r}"
            ) from exc
        if math.isfinite(value) and value > 0.0:
            voiced.append(value)
    if not voiced:
        raise ValueError("PTDB-TUG REF F0 file contains no voiced frames")
    return voiced


def parse_reference_track(text: str) -> list[float]:
    """Parse every PTDB-TUG REF frame, preserving unvoiced zeros."""
    values: list[float] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        token = stripped.split()[0]
        try:
            value = float(token)
        except ValueError as exc:
            raise ValueError(
                f"Malformed PTDB-TUG REF F0 value on line {line_number}: {token!r}"
            ) from exc
        values.append(value if math.isfinite(value) else 0.0)
    if not any(value > 0.0 for value in values):
        raise ValueError("PTDB-TUG REF F0 file contains no voiced frames")
    return values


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
            "Praat AC pitch is sampled at the REF 10 ms cadence, center-aligned "
            "to the REF frame count, and compared against positive REF F0 frames."
        ),
        "validation_boundary": (
            "External acoustic pitch reference only; not a perceptual validation claim."
        ),
    }


def _center_align(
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


def pitch_reference_metrics(
    reference_values: list[float],
    estimated_values: np.ndarray,
) -> dict[str, float | int]:
    """Return frame-level REF-vs-analyzer pitch evaluation metrics."""
    estimated, reference = _center_align(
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
    relative_error = np.abs(error) / reference[mutually_voiced]
    gross = relative_error > GROSS_PITCH_ERROR_THRESHOLD
    ratio = estimated[mutually_voiced] / reference[mutually_voiced]
    octave = ((ratio >= 1.8) & (ratio <= 2.2)) | ((ratio >= 0.45) & (ratio <= 0.55))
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


def evaluate_reference_pitch(audio_path: Path) -> dict[str, object]:
    """Compute frame-level PTDB-TUG REF metrics for one materialized row."""
    ref_path = reference_sidecar_path(audio_path)
    if not ref_path.exists():
        raise FileNotFoundError(f"PTDB-TUG REF sidecar not found: {ref_path}")
    sound = parselmouth.Sound(str(audio_path))
    track = extract_pitch_frame_track(
        sound,
        time_step=REFERENCE_TIME_STEP_S,
    )
    metrics = pitch_reference_metrics(
        parse_reference_track(ref_path.read_text()),
        track.frequencies_hz,
    )
    return {
        "method": "ptdb_tug_ref_frame_metrics_v1",
        "time_step_s": REFERENCE_TIME_STEP_S,
        "gross_pitch_error_threshold": GROSS_PITCH_ERROR_THRESHOLD,
        "alignment": "center_trim_to_shorter_track",
        "effective_floor_hz": track.effective_floor_hz,
        "effective_ceiling_hz": track.effective_ceiling_hz,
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


def _write_json_atomic(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w",
        delete=False,
        dir=path.parent,
        prefix=f"{path.name}.",
        suffix=".tmp",
        encoding="utf-8",
    ) as handle:
        temporary_path = Path(handle.name)
        try:
            json.dump(payload, handle, indent=2, sort_keys=True)
            handle.write("\n")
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
    """Download one PTDB-TUG MIC WAV and paired REF F0 sidecar."""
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

    try:
        _write_bytes_atomic(destination, mic_payload)
        _write_bytes_atomic(ref_path, ref_payload)
        _write_json_atomic(
            provenance_path(destination),
            {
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
            },
        )
    except Exception:
        destination.unlink(missing_ok=True)
        ref_path.unlink(missing_ok=True)
        provenance_path(destination).unlink(missing_ok=True)
        raise
