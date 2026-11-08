"""PTDB-TUG row selection across all 20 speakers, for the expansion study (#1367).

Every speaker contributes ``ROWS_PER_SPEAKER`` prompts: the common sentences ``sa1``
and ``sa2``, the speaker's gold-standard rows, and the rest spread evenly over the
speaker's remaining prompts in sorted order. The selection and each REF file's SHA-256
and size are committed in one TSV per speaker partition; rebuild it with
``python -m benchmarks.validation.ptdb_tug_rows`` after a change to the selection rule.
Rows also download the raw laryngograph WAV, which the study screens REF against.
"""

from __future__ import annotations

import argparse
import re
from dataclasses import dataclass
from pathlib import Path

from benchmarks.manifest_gold_standard import ARCHIVES, PITCH_ANCHORS
from benchmarks.models import CorpusEntry, SuiteManifest
from benchmarks.validation import ptdb_tug

SPEAKERS = tuple(f"F{n:02d}" for n in range(1, 11)) + tuple(f"M{n:02d}" for n in range(1, 11))
ROWS_PER_SPEAKER = 20
COMMON_PROMPTS = ("sa1", "sa2")
ROWS_DIR = Path(__file__).parent
ROW_FILE_HEADER = ("speaker_id", "utterance_id", "reference_sha256", "reference_size_bytes")


@dataclass(frozen=True)
class SelectedRow:
    """One selected PTDB-TUG utterance and its pinned REF identity."""

    speaker_id: str
    utterance_id: str
    reference_sha256: str
    reference_size_bytes: int


def row_file(partition: str) -> Path:
    """Return the committed TSV for one speaker partition (``FEMALE`` or ``MALE``)."""
    return ROWS_DIR / f"ptdb_tug_rows_{partition.lower()}.tsv"


def gold_standard_utterances(speaker_id: str) -> tuple[str, ...]:
    """Return the speaker's utterances in the gold-standard suite."""
    return tuple(a.utterance_id for a in PITCH_ANCHORS if a.speaker_id == speaker_id)


def _prompt_key(utterance_id: str) -> tuple[str, int]:
    match = re.fullmatch(r"([a-z]+)(\d+)", utterance_id)
    if match is None:
        raise ValueError(f"Unexpected PTDB-TUG utterance id: {utterance_id!r}")
    return match.group(1), int(match.group(2))


def select_utterances(
    available: list[str],
    required: tuple[str, ...],
    count: int = ROWS_PER_SPEAKER,
) -> list[str]:
    """Return ``required`` plus prompts spread evenly over the rest, ``count`` in all."""
    missing = [utterance for utterance in required if utterance not in available]
    if missing:
        raise ValueError(f"Required PTDB-TUG prompts are not listed: {missing}")
    chosen = list(dict.fromkeys(required))
    remaining = sorted((u for u in set(available) if u not in chosen), key=_prompt_key)
    extra = count - len(chosen)
    if extra > len(remaining):
        raise ValueError(f"Only {len(remaining)} prompts remain; {extra} needed")
    if extra > 0:
        step = len(remaining) / extra
        chosen += [remaining[int(index * step)] for index in range(extra)]
    return sorted(chosen, key=_prompt_key)


def listed_utterances(speaker_id: str) -> list[str]:
    """Return the utterance ids in the speaker's live REF directory listing."""
    partition = ptdb_tug.speaker_partition(speaker_id)
    url = f"{ptdb_tug.PTDB_TUG_BASE_URL}/{partition}/REF/{speaker_id}/"
    payload, _, _ = ptdb_tug._fetch_bytes(url)
    pattern = rf"ref_{speaker_id}_([a-z]+\d+)\.f0"
    return sorted(set(re.findall(pattern, payload.decode("utf-8", "replace"))), key=_prompt_key)


def load_rows() -> tuple[SelectedRow, ...]:
    """Read the committed selection for both partitions."""
    rows: list[SelectedRow] = []
    for partition in ("FEMALE", "MALE"):
        lines = row_file(partition).read_text().splitlines()
        if tuple(lines[0].split("\t")) != ROW_FILE_HEADER:
            raise ValueError(f"{row_file(partition).name} has an unexpected header")
        for line in lines[1:]:
            speaker_id, utterance_id, sha256, size = line.split("\t")
            rows.append(SelectedRow(speaker_id, utterance_id, sha256, int(size)))
    return tuple(rows)


def _entry(row: SelectedRow) -> CorpusEntry:
    gold = row.utterance_id in gold_standard_utterances(row.speaker_id)
    return CorpusEntry(
        entry_id=f"ptdb-tug-{row.speaker_id.lower()}-{row.utterance_id}",
        dataset="ptdb_tug",
        archive_key="ptdb_tug_speech_data",
        source_name=ptdb_tug.audio_source_name(row.speaker_id, row.utterance_id),
        speaker_id=row.speaker_id,
        language="en",
        bucket="external_pitch_anchor",
        expected_stressor="laryngograph-derived F0 reference with raw EGG screening",
        tags=("ptdb_tug", "ptdb_expansion", *(("gold_standard_row",) if gold else ())),
        license_note="PTDB-TUG ODbL-1.0",
        reference_source={
            "kind": "laryngograph_f0_track",
            "corpus": "PTDB-TUG",
            "license_spdx": ptdb_tug.PTDB_TUG_LICENSE,
            "audio_url": ptdb_tug.audio_url(row.speaker_id, row.utterance_id),
            "reference_url": ptdb_tug.reference_url(row.speaker_id, row.utterance_id),
            "egg_url": ptdb_tug.egg_url(row.speaker_id, row.utterance_id),
            "reference_sha256": row.reference_sha256,
            "reference_size_bytes": row.reference_size_bytes,
        },
    )


def expansion_manifest() -> SuiteManifest:
    """Return the expansion rows as a manifest the benchmark downloader materializes."""
    return SuiteManifest(
        name="ptdb-tug-expanded",
        version="v1",
        archives={"ptdb_tug_speech_data": ARCHIVES["ptdb_tug_speech_data"]},
        entries=tuple(_entry(row) for row in load_rows()),
    )


def build_row_files() -> None:
    """Select rows from the live listings, hash each selected REF file, and write the TSVs."""
    for partition in ("FEMALE", "MALE"):
        lines = ["\t".join(ROW_FILE_HEADER)]
        for speaker_id in SPEAKERS:
            if ptdb_tug.speaker_partition(speaker_id) != partition:
                continue
            required = (*COMMON_PROMPTS, *gold_standard_utterances(speaker_id))
            for utterance_id in select_utterances(listed_utterances(speaker_id), required):
                url = ptdb_tug.reference_url(speaker_id, utterance_id)
                payload, _, _ = ptdb_tug._fetch_bytes(url)
                ptdb_tug.parse_reference_frames(payload.decode("utf-8"))
                sha256 = ptdb_tug._hash_bytes(payload)
                lines.append(f"{speaker_id}\t{utterance_id}\t{sha256}\t{len(payload)}")
        row_file(partition).write_text("\n".join(lines) + "\n")


def main() -> None:
    argparse.ArgumentParser(description=build_row_files.__doc__).parse_args()
    build_row_files()


if __name__ == "__main__":
    main()
