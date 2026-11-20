"""Tests for the Vocadito corrected-F0 adapter (#1378)."""

from __future__ import annotations

import zipfile
from pathlib import Path

import numpy as np
import pytest

from benchmarks import archive_members
from benchmarks.manifest_vocadito import VOCADITO_MANIFEST
from benchmarks.validation import vocadito


def test_reference_keeps_annotation_timestamps_and_unvoiced_zeros(tmp_path: Path) -> None:
    audio = tmp_path / "vocadito-01.wav"
    vocadito.reference_sidecar_path(audio).write_text(
        "0.0,0.0\n0.0058,220.0\n0.0116,221.0\n0.0174,0.0\n"
    )

    sampled = vocadito.reference_on_grid(audio, np.array([0.0, 0.006, 0.012, 0.018, 0.03]))

    # 0.03 s is 12.6 ms past the last annotation frame, beyond half the 5.8 ms hop.
    assert sampled.tolist() == [0.0, 220.0, 221.0, 0.0, 0.0]


def test_reference_prefers_an_eligible_center_when_the_other_nearly_ties(tmp_path: Path) -> None:
    audio = tmp_path / "vocadito.wav"
    vocadito.reference_sidecar_path(audio).write_text(
        "0,170\n0.01,180\n0.020000002,200\n0.030000002,210\n"
    )

    sampled = vocadito.reference_on_grid(audio, np.array([0.0150000007, 0.0150000013]))

    assert sampled.tolist() == [180.0, 200.0]


def test_reference_without_voiced_frames_is_refused() -> None:
    with pytest.raises(ValueError, match="no voiced frames"):
        vocadito.parse_reference("0.0,0.0\n0.0058,0.0\n")


def test_zip_extraction_writes_the_f0_sidecar_beside_the_excerpt(tmp_path: Path) -> None:
    archive_path = tmp_path / "vocadito.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("Audio/vocadito_1.wav", b"RIFF-audio")
        archive.writestr("__MACOSX/Annotations/F0/._vocadito_1_f0.csv", b"resource fork")
        archive.writestr("Annotations/F0/vocadito_1_f0.csv", b"0.0,0.0\n0.0058,147.0\n")
    entry = next(e for e in VOCADITO_MANIFEST.entries if e.entry_id == "vocadito-01")
    destination = tmp_path / "out" / "vocadito-01.wav"

    archive_members._copy_zip_members(
        archive_path, VOCADITO_MANIFEST, [entry], destinations={entry.entry_id: destination}
    )

    assert destination.read_bytes() == b"RIFF-audio"
    assert vocadito.reference_sidecar_path(destination).read_bytes() == b"0.0,0.0\n0.0058,147.0\n"


def test_zip_extraction_fails_when_the_f0_sidecar_is_missing(tmp_path: Path) -> None:
    archive_path = tmp_path / "vocadito.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("Audio/vocadito_2.wav", b"RIFF-audio")
    entry = next(e for e in VOCADITO_MANIFEST.entries if e.entry_id == "vocadito-02")
    destination = tmp_path / "vocadito-02.wav"

    with pytest.raises(FileNotFoundError, match=r"vocadito_2_f0\.csv"):
        archive_members._copy_zip_members(
            archive_path, VOCADITO_MANIFEST, [entry], destinations={entry.entry_id: destination}
        )

    assert not destination.exists()
