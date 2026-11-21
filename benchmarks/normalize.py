"""Normalize raw benchmark audio into a stable analysis ingest format."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import parselmouth

from benchmarks.download import materialize_manifest
from benchmarks.download_io import _provenance_path, _write_json_atomic
from benchmarks.models import CorpusEntry, SuiteManifest
from benchmarks.paths import NORMALIZED_DIR, ensure_layout
from benchmarks.reporting import write_json
from benchmarks.suites import manifest_for_subset, subset_choices, suite_choices
from benchmarks.transfer import hash_file
from benchmarks.validation import csl, ptdb_tug, svd_reference, synthetic_formants, vocadito
from vocal_analyzer.engine.audio import PREPROCESS_TARGET_HZ, preprocess_audio

# The rate production analyses at. Audio above it is downsampled by production's own
# preprocessing step; audio at or below it keeps its rate, as in production, so a
# sub-16 kHz corpus still exercises the analyzer's low-sample-rate path.
TARGET_SAMPLE_RATE = PREPROCESS_TARGET_HZ
TARGET_PEAK = 0.99


def normalized_path(manifest: SuiteManifest, entry: CorpusEntry) -> Path:
    """Return the normalized WAV path for one corpus entry."""
    return NORMALIZED_DIR / manifest.name / entry.dataset / entry.normalized_name


def save_normalized_audio(sound: parselmouth.Sound, destination: Path) -> None:
    """Write mono WAV samples at the production analysis rate and peak limit."""
    if sound.n_channels > 1:
        sound = sound.convert_to_mono()
    sound = preprocess_audio(sound)
    if sound.values.size > 0 and float(abs(sound.values).max()) >= TARGET_PEAK:
        sound.scale_peak(TARGET_PEAK)
    destination.parent.mkdir(parents=True, exist_ok=True)
    # 32-bit PCM keeps the resampled samples production analyses in memory; 16-bit
    # rounds quiet stretches to digital silence, which drags the dB-mean intensity.
    sound.save(str(destination), parselmouth.SoundFileFormat.WAV_32)


def normalize_entry(
    manifest: SuiteManifest,
    entry: CorpusEntry,
    raw_path: Path,
    *,
    force: bool = False,
) -> Path:
    """Convert a raw file to a mono WAV at production's analysis rate (16 kHz at most)."""
    ensure_layout()
    destination = normalized_path(manifest, entry)
    if entry.dataset in {"munson_dolquist", "vctk"}:
        _normalize_pinned_audio(raw_path, destination, force=force)
        return destination
    anchor_provenance = None
    if entry.dataset == "klattwerk_anchors":
        anchor_provenance = json.loads(synthetic_formants.provenance_path(raw_path).read_text())
        normalization = {
            "raw_sha256": synthetic_formants._hash_file(raw_path),
            "sample_rate_hz": TARGET_SAMPLE_RATE,
            "peak": TARGET_PEAK,
        }
        sidecar = synthetic_formants.provenance_path(destination)
        if destination.exists() and sidecar.exists() and not force:
            previous = json.loads(sidecar.read_text())
            previous_normalization = previous.pop("normalization", None)
            if previous == anchor_provenance and previous_normalization == {
                **normalization,
                "sha256": synthetic_formants._hash_file(destination),
            }:
                return destination
    if entry.dataset == "ptdb_tug":
        _copy_ptdb_sidecars(raw_path, destination)
    if entry.dataset == "svd":
        svd_reference.copy_sidecars(raw_path, destination)
    if entry.dataset in {"synthetic_formants", "synthetic_voice_quality", "world_resynth"}:
        _copy_synthetic_sidecars(raw_path, destination)
    if entry.dataset == "vocadito":
        destination.parent.mkdir(parents=True, exist_ok=True)
        vocadito.reference_sidecar_path(destination).write_bytes(
            vocadito.reference_sidecar_path(raw_path).read_bytes()
        )
    if destination.exists() and not force and entry.dataset != "klattwerk_anchors":
        return destination

    sound = csl.read_sound(raw_path) if entry.dataset == "svd" else parselmouth.Sound(str(raw_path))
    save_normalized_audio(sound, destination)
    if entry.dataset == "ptdb_tug":
        _copy_ptdb_sidecars(raw_path, destination)
    if entry.dataset == "svd":
        svd_reference.copy_sidecars(raw_path, destination)
    if entry.dataset in {"synthetic_formants", "synthetic_voice_quality", "world_resynth"}:
        _copy_synthetic_sidecars(raw_path, destination)
    if anchor_provenance is not None:
        write_json(
            synthetic_formants.provenance_path(destination),
            {
                **anchor_provenance,
                "normalization": {
                    **normalization,
                    "sha256": synthetic_formants._hash_file(destination),
                },
            },
        )
    return destination


def _normalize_pinned_audio(raw_path: Path, destination: Path, *, force: bool) -> None:
    sidecar = _provenance_path(destination)
    source = {
        "raw_sha256": hash_file(raw_path, "sha256"),
        "sample_rate_hz": TARGET_SAMPLE_RATE,
        "peak": TARGET_PEAK,
    }
    if destination.is_file() and not force:
        try:
            cached = json.loads(sidecar.read_bytes())
        except (FileNotFoundError, ValueError):
            cached = None
        if cached == {**source, "sha256": hash_file(destination, "sha256")}:
            return

    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as scratch:
        temporary = Path(scratch) / destination.name
        save_normalized_audio(parselmouth.Sound(str(raw_path)), temporary)
        digest = hash_file(temporary, "sha256")
        temporary.replace(destination)
    _write_json_atomic(sidecar, {**source, "sha256": digest})


def _copy_ptdb_sidecars(raw_path: Path, normalized: Path) -> None:
    """Keep PTDB-TUG REF/provenance sidecars beside normalized audio."""
    normalized.parent.mkdir(parents=True, exist_ok=True)
    for source, destination in (
        (
            ptdb_tug.reference_sidecar_path(raw_path),
            ptdb_tug.reference_sidecar_path(normalized),
        ),
        (
            ptdb_tug.provenance_path(raw_path),
            ptdb_tug.provenance_path(normalized),
        ),
    ):
        if source.exists():
            destination.write_bytes(source.read_bytes())


def _copy_synthetic_sidecars(raw_path: Path, normalized: Path) -> None:
    """Keep generated-fixture provenance sidecars beside normalized audio."""
    normalized.parent.mkdir(parents=True, exist_ok=True)
    source = synthetic_formants.provenance_path(raw_path)
    if source.exists():
        synthetic_formants.provenance_path(normalized).write_bytes(source.read_bytes())


def normalize_manifest(manifest: SuiteManifest, *, force: bool = False) -> dict[str, str]:
    """Ensure the manifest is downloaded locally and normalized for analysis."""
    raw_files = materialize_manifest(manifest, force=force)
    normalized: dict[str, str] = {}
    for entry in manifest.entries:
        normalized[entry.entry_id] = str(
            normalize_entry(manifest, entry, Path(raw_files[entry.entry_id]), force=force)
        )
    return normalized


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--suite",
        choices=suite_choices(),
        default="public-seed",
        help="Benchmark suite to normalize.",
    )
    parser.add_argument(
        "--subset",
        choices=subset_choices(),
        default="all",
        help="Optional suite subset to normalize.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Rebuild normalized audio files even when they already exist.",
    )
    return parser.parse_args()


def main() -> None:
    try:
        args = _parse_args()
        manifest = manifest_for_subset(args.suite, args.subset)
        normalized = normalize_manifest(manifest, force=args.force)
        print(
            json.dumps(
                {"suite": args.suite, "subset": args.subset, "normalized": normalized},
                indent=2,
            )
        )
    except (FileNotFoundError, FileExistsError, RuntimeError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
