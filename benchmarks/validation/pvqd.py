"""PVQD natural-speech pilot anchors for benchmark coverage.

PVQD rows exercise analyzer behavior on licensed connected-speech recordings.
They are descriptive acoustic coverage only; they do not validate clinical,
diagnostic, pathology, perceptual, or listener-rating outcomes.
"""

from __future__ import annotations

from dataclasses import dataclass

PVQD_DATASET_ID = "9dz247gnyb"
PVQD_DATASET_VERSION = 4
PVQD_DATASET_DOI = "10.17632/9dz247gnyb.4"
PVQD_DATASET_URL = f"https://data.mendeley.com/datasets/{PVQD_DATASET_ID}/{PVQD_DATASET_VERSION}"
PVQD_PUBLIC_API_URL = f"https://data.mendeley.com/public-api/datasets/{PVQD_DATASET_ID}"
PVQD_LICENSE = "CC-BY-4.0"


@dataclass(frozen=True)
class PVQDNaturalSpeechAnchor:
    """One PVQD connected-speech file selected for the pilot lane."""

    entry_id: str
    filename: str
    file_id: str
    sha256: str
    size_bytes: int
    tags: tuple[str, ...]


NATURAL_SPEECH_ANCHORS: tuple[PVQDNaturalSpeechAnchor, ...] = (
    PVQDNaturalSpeechAnchor(
        entry_id="pvqd-bl01-enss",
        filename="BL01 ENSS.wav",
        file_id="5183cb8f-77ff-418d-a4cc-e2eca48cb6a5",
        sha256="c98e50f90453ec26cfe2e61acaf7a166848bfbbb2f4788c6e2f49281cee37e62",
        size_bytes=2_417_152,
        tags=("baseline_label", "connected_speech", "cape_v_sentence_set"),
    ),
    PVQDNaturalSpeechAnchor(
        entry_id="pvqd-bl02-enss",
        filename="BL02 ENSS.wav",
        file_id="73f751bc-10cd-4551-9f07-479e1ef2a8ac",
        sha256="a1603f9d04b9c004b4f886c6eee8397d530c8f6a79eea2962f7b096f533b2b3b",
        size_bytes=2_976_816,
        tags=("baseline_label", "connected_speech", "cape_v_sentence_set"),
    ),
    PVQDNaturalSpeechAnchor(
        entry_id="pvqd-bl03-enss",
        filename="BL03 ENSS.wav",
        file_id="7be55d9e-a714-4aaa-a34f-f342c26adbf5",
        sha256="989a72597e06da51d6da550812ebcd9f757bb5c1df98e5551015c5cd1ea9206c",
        size_bytes=2_905_488,
        tags=("baseline_label", "connected_speech", "cape_v_sentence_set"),
    ),
)


def reference_source(anchor: PVQDNaturalSpeechAnchor) -> dict[str, object]:
    """Return the pinned source identity for one PVQD Mendeley file."""
    return {
        "kind": "mendeley_public_file",
        "dataset": "PVQD",
        "dataset_doi": PVQD_DATASET_DOI,
        "dataset_version": PVQD_DATASET_VERSION,
        "dataset_url": PVQD_DATASET_URL,
        "file_id": anchor.file_id,
        "filename": anchor.filename,
        "sha256": anchor.sha256,
        "size_bytes": anchor.size_bytes,
        "validation_boundary": (
            "Licensed natural-speech acoustic coverage only; not perceptual, listener, "
            "diagnostic, pathology, clinical, or outcome validation."
        ),
    }
