"""SpAA-LAB sustained-vowel formant acoustic anchor metadata."""

from __future__ import annotations

from dataclasses import dataclass

SPAA_RECORD_URL = "https://zenodo.org/records/17611711"
SPAA_DOI = "10.5281/zenodo.17611711"
SPAA_LICENSE = "CC-BY-4.0"
SOURCE_BASELINE = "sustained-vowel-v15-clean-provenance"
SOURCE_GIT_SHA = "d9fd9ede145c80161429f722da1c27e4e0c8708c"
SOURCE_GIT_DIRTY = False
SOURCE_PARSELMOUTH_VERSION = "0.4.7"
REPRODUCTION_COMMAND = (
    "git switch main && git checkout d9fd9ede145c80161429f722da1c27e4e0c8708c "
    "&& "
    "uv run python -m benchmarks.run --suite sustained-vowel --json "
    "&& uv run python -m benchmarks.compare bless <run_dir> "
    "sustained-vowel-v15-clean-provenance "
    "--suite sustained-vowel"
)
REPRODUCTION_NOTE = (
    "The source baseline was regenerated from clean git metadata and carries "
    "the same pinned formant values as the prior dirty-provenance bundle."
)


@dataclass(frozen=True)
class SpAAFormantAnchor:
    """One selected SpAA-LAB sustained vowel plus pinned formant summaries."""

    entry_id: str
    source_name: str
    speaker_id: str
    relation_group: str
    relation_role: str
    tags: tuple[str, ...]
    f1_median: float
    f2_median: float
    f3_median: float
    formant_ceiling_hz: float
    num_voiced_frames: int


FORMANT_ANCHORS: tuple[SpAAFormantAnchor, ...] = (
    SpAAFormantAnchor(
        entry_id="spaa-female-a",
        source_name="A_female.wav",
        speaker_id="spaa-female",
        relation_group="sustained-vowel-female",
        relation_role="a",
        tags=("anchor", "sustained_vowel", "female", "open"),
        f1_median=1049.1,
        f2_median=1389.8,
        f3_median=2771.6,
        formant_ceiling_hz=5500.0,
        num_voiced_frames=1131,
    ),
    SpAAFormantAnchor(
        entry_id="spaa-female-e",
        source_name="E_female.wav",
        speaker_id="spaa-female",
        relation_group="sustained-vowel-female",
        relation_role="e",
        tags=("anchor", "sustained_vowel", "female", "front"),
        f1_median=647.1,
        f2_median=2166.9,
        f3_median=2867.6,
        formant_ceiling_hz=5500.0,
        num_voiced_frames=1027,
    ),
    SpAAFormantAnchor(
        entry_id="spaa-female-i",
        source_name="I_female.wav",
        speaker_id="spaa-female",
        relation_group="sustained-vowel-female",
        relation_role="i",
        tags=("anchor", "sustained_vowel", "female", "front"),
        f1_median=273.0,
        f2_median=2593.0,
        f3_median=3556.9,
        formant_ceiling_hz=5500.0,
        num_voiced_frames=1023,
    ),
    SpAAFormantAnchor(
        entry_id="spaa-female-o",
        source_name="O_female.wav",
        speaker_id="spaa-female",
        relation_group="sustained-vowel-female",
        relation_role="o",
        tags=("anchor", "sustained_vowel", "female", "back"),
        f1_median=763.5,
        f2_median=1101.8,
        f3_median=2763.5,
        formant_ceiling_hz=5500.0,
        num_voiced_frames=1135,
    ),
    SpAAFormantAnchor(
        entry_id="spaa-female-u",
        source_name="U_female.wav",
        speaker_id="spaa-female",
        relation_group="sustained-vowel-female",
        relation_role="u",
        tags=("anchor", "sustained_vowel", "female", "back"),
        f1_median=380.6,
        f2_median=693.7,
        f3_median=2630.3,
        formant_ceiling_hz=5500.0,
        num_voiced_frames=1031,
    ),
    SpAAFormantAnchor(
        entry_id="spaa-male-a",
        source_name="A_male.wav",
        speaker_id="spaa-male",
        relation_group="sustained-vowel-male",
        relation_role="a",
        tags=("anchor", "sustained_vowel", "male", "open"),
        f1_median=679.5,
        f2_median=1160.1,
        f3_median=2647.6,
        formant_ceiling_hz=5000.0,
        num_voiced_frames=881,
    ),
    SpAAFormantAnchor(
        entry_id="spaa-male-e",
        source_name="E_male.wav",
        speaker_id="spaa-male",
        relation_group="sustained-vowel-male",
        relation_role="e",
        tags=("anchor", "sustained_vowel", "male", "front"),
        f1_median=467.1,
        f2_median=1731.3,
        f3_median=2522.1,
        formant_ceiling_hz=5000.0,
        num_voiced_frames=898,
    ),
    SpAAFormantAnchor(
        entry_id="spaa-male-i",
        source_name="I_male.wav",
        speaker_id="spaa-male",
        relation_group="sustained-vowel-male",
        relation_role="i",
        tags=("anchor", "sustained_vowel", "male", "front"),
        f1_median=328.8,
        f2_median=2108.6,
        f3_median=2699.1,
        formant_ceiling_hz=5000.0,
        num_voiced_frames=843,
    ),
    SpAAFormantAnchor(
        entry_id="spaa-male-o",
        source_name="O_male.wav",
        speaker_id="spaa-male",
        relation_group="sustained-vowel-male",
        relation_role="o",
        tags=("anchor", "sustained_vowel", "male", "back"),
        f1_median=574.2,
        f2_median=1035.5,
        f3_median=2605.9,
        formant_ceiling_hz=5000.0,
        num_voiced_frames=838,
    ),
    SpAAFormantAnchor(
        entry_id="spaa-male-u",
        source_name="U_male.wav",
        speaker_id="spaa-male",
        relation_group="sustained-vowel-male",
        relation_role="u",
        tags=("anchor", "sustained_vowel", "male", "back"),
        f1_median=377.4,
        f2_median=794.3,
        f3_median=2607.0,
        formant_ceiling_hz=5000.0,
        num_voiced_frames=936,
    ),
)


def expected_values(anchor: SpAAFormantAnchor) -> dict[str, dict[str, float]]:
    """Return analyzer-shaped expected whole-recording formant values."""
    return {
        "formants": {
            "f1_median": anchor.f1_median,
            "f2_median": anchor.f2_median,
            "f3_median": anchor.f3_median,
        }
    }


def reference_source(anchor: SpAAFormantAnchor) -> dict[str, object]:
    """Return manifest provenance for one SpAA-LAB formant-reference row."""
    return {
        "kind": "review_pinned_sustained_vowel_formants",
        "corpus": "SpAA-LAB Vowels",
        "license_spdx": SPAA_LICENSE,
        "doi": SPAA_DOI,
        "record_url": SPAA_RECORD_URL,
        "source_name": anchor.source_name,
        "source_baseline": SOURCE_BASELINE,
        "source_git_sha": SOURCE_GIT_SHA,
        "source_git_dirty": SOURCE_GIT_DIRTY,
        "source_parselmouth_version": SOURCE_PARSELMOUTH_VERSION,
        "reproduction_command": REPRODUCTION_COMMAND,
        "reproduction_note": REPRODUCTION_NOTE,
        "expected_values_method": (
            "Pinned whole-recording F1/F2/F3 medians from the reviewed "
            "sustained-vowel-v15-clean-provenance acoustic benchmark run on "
            "licensed SpAA-LAB audio; these are reproducibility anchors, not "
            "independent published formant measurements. Per-vowel formants "
            "remain additive and descriptive."
        ),
        "formant_ceiling_hz": anchor.formant_ceiling_hz,
        "num_voiced_frames": anchor.num_voiced_frames,
        "validation_boundary": (
            "Licensed acoustic formant reproducibility anchor only; not "
            "perceptual, listener, gender-classification, or clinical validation."
        ),
    }
