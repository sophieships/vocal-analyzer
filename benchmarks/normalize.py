"""Normalize raw benchmark audio into a stable analysis ingest format."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import parselmouth

from benchmarks.download import materialize_manifest
from benchmarks.manifest_public import PUBLIC_SEED_MANIFEST
from benchmarks.models import CorpusEntry, SuiteManifest
from benchmarks.paths import NORMALIZED_DIR, ensure_layout

TARGET_SAMPLE_RATE = 44_100
TARGET_PEAK = 0.99


def normalized_path(manifest: SuiteManifest, entry: CorpusEntry) -> Path:
    """Return the normalized WAV path for one corpus entry."""
    return NORMALIZED_DIR / manifest.name / entry.dataset / entry.normalized_name


def normalize_entry(
    manifest: SuiteManifest,
    entry: CorpusEntry,
    raw_path: Path,
    *,
    force: bool = False,
) -> Path:
    """Convert a raw file to mono 44.1 kHz WAV for deterministic analysis."""
    ensure_layout()
    destination = normalized_path(manifest, entry)
    if destination.exists() and not force:
        return destination

    sound = parselmouth.Sound(str(raw_path))
    if sound.n_channels > 1:
        sound = sound.convert_to_mono()
    if int(sound.sampling_frequency) != TARGET_SAMPLE_RATE:
        sound = sound.resample(TARGET_SAMPLE_RATE, 50)
    if sound.values.size > 0 and float(abs(sound.values).max()) >= TARGET_PEAK:
        sound.scale_peak(TARGET_PEAK)

    destination.parent.mkdir(parents=True, exist_ok=True)
    sound.save(str(destination), parselmouth.SoundFileFormat.WAV)
    return destination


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
        "--force",
        action="store_true",
        help="Rebuild normalized audio files even when they already exist.",
    )
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    normalized = normalize_manifest(PUBLIC_SEED_MANIFEST, force=args.force)
    print(json.dumps({"suite": PUBLIC_SEED_MANIFEST.name, "normalized": normalized}, indent=2))


if __name__ == "__main__":
    main()
