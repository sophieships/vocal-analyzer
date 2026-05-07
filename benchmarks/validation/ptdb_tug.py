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

from benchmarks.models import ArchiveSpec, CorpusEntry

PTDB_TUG_BASE_URL = "https://www2.spsc.tugraz.at/databases/PTDB-TUG/SPEECH%20DATA"
PTDB_TUG_LICENSE = "ODbL-1.0"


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
    return (
        f"{PTDB_TUG_BASE_URL}/{speaker_partition(speaker_id)}/MIC/"
        f"{speaker_id}/{filename}"
    )


def reference_url(speaker_id: str, utterance_id: str) -> str:
    """Return the official per-file laryngograph-derived REF F0 URL."""
    filename = urllib.parse.quote(reference_source_name(speaker_id, utterance_id))
    return (
        f"{PTDB_TUG_BASE_URL}/{speaker_partition(speaker_id)}/REF/"
        f"{speaker_id}/{filename}"
    )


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
        "expected_values_method": (
            "mean/median over positive REF F0 frames; REF voiced fraction is "
            "recorded as descriptive provenance only"
        ),
        "validation_boundary": (
            "External acoustic pitch reference only; not a perceptual validation claim."
        ),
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
