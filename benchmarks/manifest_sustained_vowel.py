"""Sustained-vowel anchor corpus used for formant-focused regression checks."""

from __future__ import annotations

from dataclasses import replace

from benchmarks.models import ArchiveSpec, CorpusEntry, SuiteManifest

ARCHIVES: dict[str, ArchiveSpec] = {
    "spaa_vowels": ArchiveSpec(
        key="spaa_vowels",
        url=(
            "https://zenodo.org/api/records/17611711/files/"
            "SpAA-LAB/Vowels-Recordings-vowels.zip/content"
        ),
        format="zip",
        expected_digest="b525a01d4b479cea91407ec63426524eb39423ae81338b2ba5f3c306e3a63e81",
        note=(
            "SpAA-LAB sustained-vowel recordings from Zenodo "
            "(5 vowels x male/female, CC-BY 4.0)."
        ),
    ),
}

ARCHIVES = {
    key: replace(
        spec,
        license_spdx="CC-BY-4.0",
        commercial_use=True,
        redistribution="attribution",
    )
    for key, spec in ARCHIVES.items()
}


def _entry(
    *,
    entry_id: str,
    source_name: str,
    speaker_id: str,
    relation_group: str,
    relation_role: str,
    tags: tuple[str, ...],
) -> CorpusEntry:
    return CorpusEntry(
        entry_id=entry_id,
        dataset="spaa_vowels",
        archive_key="spaa_vowels",
        source_name=source_name,
        speaker_id=speaker_id,
        language="und",
        bucket="formant_anchor",
        expected_stressor="sustained vowel anchor",
        tags=tags,
        relation_group=relation_group,
        relation_role=relation_role,
        license_note="CC-BY 4.0 via Zenodo",
    )


ENTRIES: tuple[CorpusEntry, ...] = (
    _entry(
        entry_id="spaa-female-a",
        source_name="A_female.wav",
        speaker_id="spaa-female",
        relation_group="sustained-vowel-female",
        relation_role="a",
        tags=("baseline", "anchor", "sustained_vowel", "female", "open"),
    ),
    _entry(
        entry_id="spaa-female-e",
        source_name="E_female.wav",
        speaker_id="spaa-female",
        relation_group="sustained-vowel-female",
        relation_role="e",
        tags=("baseline", "anchor", "sustained_vowel", "female", "front"),
    ),
    _entry(
        entry_id="spaa-female-i",
        source_name="I_female.wav",
        speaker_id="spaa-female",
        relation_group="sustained-vowel-female",
        relation_role="i",
        tags=("baseline", "anchor", "sustained_vowel", "female", "front"),
    ),
    _entry(
        entry_id="spaa-female-o",
        source_name="O_female.wav",
        speaker_id="spaa-female",
        relation_group="sustained-vowel-female",
        relation_role="o",
        tags=("baseline", "anchor", "sustained_vowel", "female", "back"),
    ),
    _entry(
        entry_id="spaa-female-u",
        source_name="U_female.wav",
        speaker_id="spaa-female",
        relation_group="sustained-vowel-female",
        relation_role="u",
        tags=("baseline", "anchor", "sustained_vowel", "female", "back"),
    ),
    _entry(
        entry_id="spaa-male-a",
        source_name="A_male.wav",
        speaker_id="spaa-male",
        relation_group="sustained-vowel-male",
        relation_role="a",
        tags=("baseline", "anchor", "sustained_vowel", "male", "open"),
    ),
    _entry(
        entry_id="spaa-male-e",
        source_name="E_male.wav",
        speaker_id="spaa-male",
        relation_group="sustained-vowel-male",
        relation_role="e",
        tags=("baseline", "anchor", "sustained_vowel", "male", "front"),
    ),
    _entry(
        entry_id="spaa-male-i",
        source_name="I_male.wav",
        speaker_id="spaa-male",
        relation_group="sustained-vowel-male",
        relation_role="i",
        tags=("baseline", "anchor", "sustained_vowel", "male", "front"),
    ),
    _entry(
        entry_id="spaa-male-o",
        source_name="O_male.wav",
        speaker_id="spaa-male",
        relation_group="sustained-vowel-male",
        relation_role="o",
        tags=("baseline", "anchor", "sustained_vowel", "male", "back"),
    ),
    _entry(
        entry_id="spaa-male-u",
        source_name="U_male.wav",
        speaker_id="spaa-male",
        relation_group="sustained-vowel-male",
        relation_role="u",
        tags=("baseline", "anchor", "sustained_vowel", "male", "back"),
    ),
)

SUSTAINED_VOWEL_MANIFEST = SuiteManifest(
    name="sustained-vowel",
    version="v1",
    archives=ARCHIVES,
    entries=ENTRIES,
)
