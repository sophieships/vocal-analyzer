"""Vocadito solo-singing rows scored against the musician-corrected F0 tracks (#1378).

Vocadito (Bittner et al. 2021, Zenodo 5578807, CC-BY-4.0) holds 40 unaccompanied excerpts from
29 singers at 44.1 kHz. One musician corrected pYIN output per track; the F0 CSVs carry their own
timestamps (256-sample hop), which the scoring reads directly.
"""

from __future__ import annotations

import csv
import io
from pathlib import Path

import numpy as np

from benchmarks.validation import reference_tracks
from vocal_analyzer.benchmark_reader.result_payloads import PitchReferencePayload

ARCHIVE_URL = "https://zenodo.org/api/records/5578807/files/vocadito.zip/content"
ARCHIVE_SHA256 = "e0d6b99d3f9c594afe5ae5c4d7bdacebe569e53b809e90b89d1c771c4f9990e3"
LICENSE = "CC-BY-4.0"
REFERENCE_KIND = "vocadito_corrected_f0_track"
# (track, singer, language) from the corpus's vocadito_metadata.csv.
TRACKS: tuple[tuple[int, str, str], ...] = (
    (1, "S1", "Tagalog"), (2, "S2", "Spanish"), (3, "S1", "Tagalog"),
    (4, "S3", "Catalan/Valencian"), (5, "S4", "Catalan/Valencian"), (6, "S5", "English"),
    (7, "S6", "Tagalog"), (8, "S1", "Tagalog"), (9, "S6", "Tagalog"), (10, "S7", "English"),
    (11, "S8", "English"), (12, "S9", "English"), (13, "S10", "French"), (14, "S11", "English"),
    (15, "S12", "English"), (16, "S6", "Tagalog"), (17, "S12", "none"), (18, "S13", "English"),
    (19, "S14", "English"), (20, "S15", "English"), (21, "S16", "English"),
    (22, "S17", "English"), (23, "S18", "French"), (24, "S19", "French"), (25, "S20", "French"),
    (26, "S21", "French"), (27, "S22", "French"), (28, "S21", "French"), (29, "S23", "French"),
    (30, "S24", "French+English"), (31, "S23", "French"), (32, "S25", "English"),
    (33, "S26", "English"), (34, "S27", "English"), (35, "S28", "Mandarin"),
    (36, "S28", "Mandarin"), (37, "S29", "Hawaiian+English"), (38, "S29", "English"),
    (39, "S29", "English"), (40, "S9", "English"),
)  # fmt: skip


def audio_member(track: int) -> str:
    """Return the archive member name of one excerpt's audio."""
    return f"vocadito_{track}.wav"


def reference_member(track: int) -> str:
    """Return the archive member name of one excerpt's corrected F0 CSV."""
    return f"vocadito_{track}_f0.csv"


def reference_sidecar_path(audio_path: Path) -> Path:
    """Return where the F0 CSV is kept beside an extracted or normalized WAV."""
    return audio_path.with_name(f"{audio_path.stem}.f0.csv")


def reference_source(track: int, singer: str) -> dict[str, object]:
    """Return manifest provenance for one excerpt."""
    return {
        "kind": REFERENCE_KIND,
        "corpus": "Vocadito",
        "license_spdx": LICENSE,
        "publication": (
            "Bittner, Pasalo, Bosch, Meseguer-Brocal and Rubinstein (2021), "
            "vocadito: A dataset of solo vocals with f0, note, and lyric annotations"
        ),
        "archive_url": ARCHIVE_URL,
        "archive_sidecar": reference_member(track),
        "singer": singer,
        "validation_boundary": (
            "Musician-corrected pYIN F0 on consumer-device singing; acoustic pitch only."
        ),
    }


def parse_reference(text: str) -> tuple[np.ndarray, np.ndarray]:
    """Parse ``time,f0`` rows; 0 Hz marks a frame with no F0."""
    rows = [row for row in csv.reader(io.StringIO(text)) if row]
    try:
        values = np.asarray([[float(t), float(f)] for t, f, *_ in rows], dtype=float)
    except ValueError as exc:
        raise ValueError(f"Malformed Vocadito F0 row: {exc}") from exc
    if values.size == 0 or not (values[:, 1] > 0.0).any():
        raise ValueError("Vocadito F0 file contains no voiced frames")
    return values[:, 0], values[:, 1]


def reference_on_grid(audio_path: Path, grid_s: np.ndarray) -> np.ndarray:
    """Sample the corrected F0 at grid times by nearest annotation frame."""
    times_s, f0_hz = parse_reference(reference_sidecar_path(audio_path).read_text())
    return reference_tracks.nearest_frame_values(reference_tracks.Track(times_s, f0_hz), grid_s)


def evaluate_reference_pitch(audio_path: Path) -> PitchReferencePayload:
    """Score the shipped pitch track against the corrected F0 with the PTDB frame metrics."""
    return reference_tracks.evaluate_track_reference(
        audio_path, "vocadito_corrected_f0_frame_metrics_v1", reference_on_grid
    )
