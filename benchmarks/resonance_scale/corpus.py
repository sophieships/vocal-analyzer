"""The speech the resonance scale templates are trained on and evaluated with.

Each LibriSpeech split is downloaded once and its FLAC files extracted under
``CORPUS_DIR/librispeech/<split>/``. A speaker contributes at most ``FILES_PER_SPEAKER``
utterances, evenly spaced in file-name order.
"""

from __future__ import annotations

import tarfile
from pathlib import Path

from benchmarks.download import download_archive
from benchmarks.models import ArchiveSpec
from vocal_analyzer.benchmark_reader.paths import CORPUS_DIR

FILES_PER_SPEAKER = 60

ARCHIVES = {
    "librispeech_dev_clean": ArchiveSpec(
        key="librispeech_dev_clean",
        url="https://www.openslr.org/resources/12/dev-clean.tar.gz",
        format="tar.gz",
        expected_digest="76f87d090650617fca0cac8f88b9416e0ebf80350acb97b343a85fa903728ab3",
        license_spdx="CC-BY-4.0",
        commercial_use=True,
        redistribution="attribution",
        note=(
            "LibriSpeech dev-clean, 40 speakers of read English (Panayotov et al. 2015, "
            "openslr.org/12, 337 MB)."
        ),
    ),
    "librispeech_test_clean": ArchiveSpec(
        key="librispeech_test_clean",
        url="https://www.openslr.org/resources/12/test-clean.tar.gz",
        format="tar.gz",
        expected_digest="39fde525e59672dc6d1551919b1478f724438a95aa55f874b576be21967e6c23",
        license_spdx="CC-BY-4.0",
        commercial_use=True,
        redistribution="attribution",
        note=(
            "LibriSpeech test-clean, 40 speakers of read English held out from training "
            "(Panayotov et al. 2015, openslr.org/12, 346 MB)."
        ),
    ),
}


def split_dir(split: str) -> Path:
    """The extracted split, downloading and extracting it when it is not complete."""
    target = CORPUS_DIR / "librispeech" / split
    marker = target / ".extracted"
    if not marker.exists():
        archive = download_archive(ARCHIVES[f"librispeech_{split.replace('-', '_')}"])
        with tarfile.open(archive, "r:gz") as tar:
            members = [m for m in tar.getmembers() if m.name.endswith(".flac")]
            tar.extractall(target, members=members, filter="data")
        marker.touch()
    return target / "LibriSpeech" / split


def speaker_files(split: str) -> dict[str, list[Path]]:
    """Each speaker's utterances, speakers and files in name order."""
    selected = {}
    for speaker in sorted(p for p in split_dir(split).iterdir() if p.is_dir()):
        files = sorted(speaker.glob("*/*.flac"))
        step = max(1, len(files) // FILES_PER_SPEAKER)
        selected[speaker.name] = files[::step][:FILES_PER_SPEAKER]
    return selected
