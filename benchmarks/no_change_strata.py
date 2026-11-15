"""Groups of recordings of an unchanged voice, by stratum, for the no-change harness (#1376).

A stratum is a list of groups; a group is one speaker's recordings that should measure the
same. ``same_text_same_session`` pairs the two RAVDESS repetitions of one sentence;
``different_text_same_session`` groups one speaker's different PTDB-TUG or CMU ARCTIC
sentences; ``duration_k<k>`` groups disjoint concatenations of k of those sentences.
Another stratum (recording months, devices) only has to supply its groups.
"""

from __future__ import annotations

import random
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from benchmarks.manifest_public import ARCHIVES, CMU_JMK_ARCHIVE
from benchmarks.models import CorpusEntry, SuiteManifest
from benchmarks.validation import ptdb_tug_rows

SAME_TEXT = "same_text_same_session"
DIFFERENT_TEXT = "different_text_same_session"
RAVDESS_ACTORS = tuple(range(1, 25))
# Neutral is recorded at normal intensity only; calm at normal and strong.
RAVDESS_EMOTION_INTENSITIES = ((1, 1), (2, 1), (2, 2))
ARCTIC_SPEAKERS = ("bdl", "clb", "jmk", "rms", "slt")
ARCTIC_SENTENCES = 32
_RAVDESS_NAME = re.compile(r"(\d\d)-(\d\d)-(\d\d)-(\d\d)-(\d\d)-(\d\d)-(\d\d)\.wav")


@dataclass(frozen=True)
class Group:
    """Recordings of one speaker that should measure the same, in member order."""

    group_id: str
    speaker_id: str
    members: tuple[Path, ...]


@dataclass(frozen=True)
class Stratum:
    """One no-change condition; ``ordered`` when member order means take order."""

    name: str
    groups: tuple[Group, ...]
    ordered: bool = False


@dataclass(frozen=True)
class RavdessName:
    """The seven fields of a RAVDESS file name."""

    modality: int
    channel: int
    emotion: int
    intensity: int
    statement: int
    repetition: int
    actor: int


def parse_ravdess_name(name: str) -> RavdessName:
    """Parse ``MM-VC-EE-II-SS-RR-AA.wav``; raises ValueError for any other name."""
    match = _RAVDESS_NAME.fullmatch(Path(name).name)
    if match is None:
        raise ValueError(f"Not a RAVDESS file name: {name!r}")
    return RavdessName(*(int(field) for field in match.groups()))


def ravdess_member(name: str) -> tuple[str, str, int] | None:
    """Return (group id, speaker id, repetition) for an audio-only neutral or calm speech file."""
    parsed = parse_ravdess_name(name)
    if (parsed.modality, parsed.channel) != (3, 1) or parsed.emotion not in (1, 2):
        return None
    group_id = (
        f"ravdess-a{parsed.actor:02d}-e{parsed.emotion:02d}"
        f"-i{parsed.intensity:02d}-s{parsed.statement:02d}"
    )
    return group_id, f"ravdess-actor{parsed.actor:02d}", parsed.repetition


def ravdess_source_names(actors: Iterable[int] = RAVDESS_ACTORS) -> list[str]:
    """Every neutral and calm speech file name for ``actors``."""
    return [
        f"03-01-{emotion:02d}-{intensity:02d}-{statement:02d}-{repetition:02d}-{actor:02d}.wav"
        for actor in actors
        for emotion, intensity in RAVDESS_EMOTION_INTENSITIES
        for statement in (1, 2)
        for repetition in (1, 2)
    ]


def _entry(entry_id: str, dataset: str, archive_key: str, source: str, speaker: str) -> CorpusEntry:
    return CorpusEntry(
        entry_id=entry_id,
        dataset=dataset,
        archive_key=archive_key,
        source_name=source,
        speaker_id=speaker,
        language="en",
        bucket="no_change",
        expected_stressor="unchanged voice",
    )


def ravdess_manifest() -> SuiteManifest:
    """RAVDESS neutral and calm speech, extracted from the public-seed speech archive."""
    entries = tuple(
        _entry(Path(name).stem, "ravdess", "ravdess_speech", name, member[1])
        for name in ravdess_source_names()
        if (member := ravdess_member(name)) is not None
    )
    archives = {"ravdess_speech": ARCHIVES["ravdess_speech"]}
    return SuiteManifest(name="no-change", version="v1", archives=archives, entries=entries)


def arctic_manifest() -> SuiteManifest:
    """The first ``ARCTIC_SENTENCES`` a-set sentences of each CMU ARCTIC speaker."""
    entries = tuple(
        _entry(f"cmu-{s}-a{n:04d}", "cmu_arctic", f"cmu_{s}", f"arctic_a{n:04d}.wav", f"arctic-{s}")
        for s in ARCTIC_SPEAKERS
        for n in range(1, ARCTIC_SENTENCES + 1)
    )
    archives = {f"cmu_{s}": ARCHIVES.get(f"cmu_{s}", CMU_JMK_ARCHIVE) for s in ARCTIC_SPEAKERS}
    return SuiteManifest(name="no-change", version="v1", archives=archives, entries=entries)


@dataclass(frozen=True)
class CorpusSource:
    """A corpus feeding one stratum: its manifest and each entry's (group, speaker, order)."""

    name: str
    stratum: str
    manifest: Callable[[], SuiteManifest]
    member: Callable[[CorpusEntry], tuple[str, str, object] | None]


def _by_speaker(entry: CorpusEntry, speaker: str) -> tuple[str, str, object]:
    return speaker, speaker, entry.entry_id


SOURCES: dict[str, CorpusSource] = {
    "ravdess": CorpusSource(
        "ravdess", SAME_TEXT, ravdess_manifest, lambda e: ravdess_member(e.source_name)
    ),
    "ptdb-tug": CorpusSource(
        "ptdb-tug",
        DIFFERENT_TEXT,
        ptdb_tug_rows.expansion_manifest,
        lambda e: _by_speaker(e, f"ptdb-{e.speaker_id}"),
    ),
    "cmu-arctic": CorpusSource(
        "cmu-arctic", DIFFERENT_TEXT, arctic_manifest, lambda e: _by_speaker(e, e.speaker_id)
    ),
}


def speaker_of(source: CorpusSource, entry: CorpusEntry) -> str | None:
    """The stratum speaker id of one entry, or None when the source leaves it out."""
    member = source.member(entry)
    return member[1] if member is not None else None


def group_entries(
    source: CorpusSource, entries: Iterable[CorpusEntry], paths: dict[str, str]
) -> list[Group]:
    """Group materialized entries; members follow the source's order key."""
    rows: dict[tuple[str, str], list[tuple[object, Path]]] = {}
    for entry in entries:
        member = source.member(entry)
        if member is not None:
            group_id, speaker, order = member
            rows.setdefault((group_id, speaker), []).append((order, Path(paths[entry.entry_id])))
    return [
        Group(
            group_id, speaker, tuple(path for _, path in sorted(members, key=lambda m: str(m[0])))
        )
        for (group_id, speaker), members in sorted(rows.items())
    ]


def duration_draws(members: Sequence[str], k: int, *, seed: int, key: str) -> list[tuple[str, ...]]:
    """Split a seeded shuffle of ``members`` into disjoint draws of ``k``; leftovers are unused."""
    order = list(members)
    random.Random(f"{seed}:{key}:{k}").shuffle(order)
    return [tuple(order[i : i + k]) for i in range(0, len(order) - k + 1, k)]
