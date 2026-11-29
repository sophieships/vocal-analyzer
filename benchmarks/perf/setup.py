"""Copy an audio file into the performance benchmark fixture location."""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

import parselmouth

from benchmarks.perf.fixture_paths import DEFAULT_FIXTURE, ensure_perf_layout

SUPPORTED_EXTENSIONS = {".aif", ".aiff", ".flac", ".mp3", ".ogg", ".wav"}


def setup_fixture(source: Path) -> Path:
    """Copy *source* to the fixture location and return the destination path."""
    if not source.exists():
        raise FileNotFoundError(f"Source file not found: {source}")

    source_suffix = source.suffix.lower()
    if source_suffix not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            f"Unsupported format '{source.suffix}'. "
            f"Supported: {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
        )

    ensure_perf_layout()
    destination = DEFAULT_FIXTURE.with_suffix(source_suffix)
    shutil.copy2(source, destination)
    return destination


def print_fixture_info(path: Path) -> None:
    """Print audio metadata for the installed fixture."""
    try:
        sound = parselmouth.Sound(str(path))
    except Exception as exc:
        raise ValueError(f"Failed to load fixture audio: {path}") from exc
    duration = sound.get_total_duration()
    print(f"Fixture installed: {path}")
    print(f"  Duration:    {duration:.1f}s ({duration / 60:.1f} min)")
    print(f"  Sample rate: {int(sound.sampling_frequency)} Hz")
    print(f"  Channels:    {sound.n_channels}")
    print(f"  Array size:  {sound.values.nbytes / 1024 / 1024:.1f} MB")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source",
        type=Path,
        required=True,
        help="Path to the audio file to use as the performance fixture.",
    )
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    try:
        dest = setup_fixture(args.source)
        print_fixture_info(dest)
    except (FileNotFoundError, ValueError) as exc:
        if "dest" in locals() and dest.exists():
            dest.unlink()
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
