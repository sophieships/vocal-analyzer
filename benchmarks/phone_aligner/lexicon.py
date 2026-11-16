"""Pronunciations from CMUdict (BSD-2-Clause), the permissive replacement for an espeak phonemizer.

Every candidate is forced with the same pronunciation of each word: CMUdict's first entry, or,
for a word CMUdict lacks, the reference alignment's phones for that word token (counted in the
report as ``reference_pronunciations``). The vowel label of every interval therefore comes from
the text, never from measured formants.
"""

from __future__ import annotations

from benchmarks.models import ArchiveSpec
from benchmarks.paths import DOWNLOADS_DIR
from benchmarks.phone_aligner.corpus import Utterance, fetch

CMUDICT = ArchiveSpec(
    key="cmudict",
    url=(
        "https://raw.githubusercontent.com/cmusphinx/cmudict/"
        "74790861f652b15e4ac49015a90074ad62a27690/cmudict.dict"
    ),
    format="pinned_http_files",
    expected_digest="81917843c7f44ce2b094ac63873c2c7a4cf802040792c455ba3ca406891c3d22",
    license_spdx="BSD-2-Clause",
    commercial_use=True,
    redistribution="attribution",
    note="CMU Pronouncing Dictionary, 135k words, ARPAbet with stress (3.6 MB).",
)

VOWELS = frozenset(
    ("AA", "AE", "AH", "AO", "AW", "AY", "EH", "ER", "EY", "IH", "IY", "OW", "OY", "UH", "UW")
)

Lexicon = dict[str, tuple[str, ...]]


def base(label: str) -> str:
    """ARPAbet label without its stress digit: ``AH0`` -> ``AH``."""
    return label.rstrip("012")


def stress(label: str) -> int | None:
    """The stress digit of a vowel label, or None for a consonant."""
    return int(label[-1]) if label[-1:].isdigit() else None


def is_vowel(label: str) -> bool:
    return base(label) in VOWELS


def parse(text: str) -> Lexicon:
    """First pronunciation of every word; ``word(2)`` alternatives and ``#`` comments dropped."""
    lexicon: Lexicon = {}
    for line in text.splitlines():
        entry = line.split("#", 1)[0].split()
        if len(entry) >= 2 and "(" not in entry[0]:
            lexicon.setdefault(entry[0], tuple(entry[1:]))
    return lexicon


def load() -> Lexicon:
    return parse(fetch(CMUDICT, DOWNLOADS_DIR / "cmudict.dict").read_text())


def pronounce(
    words: tuple[str, ...],
    lexicon: Lexicon,
    utterance: Utterance,
    reference_index: tuple[int | None, ...],
) -> tuple[tuple[tuple[str, ...], ...], int]:
    """Phones for each of ``words`` and how many came from the reference alignment.

    ``reference_index[i]`` is the reference word that transcript word ``i`` stands for, or None
    for a word the edit simulation put in; an out-of-dictionary inserted word gets no phones.
    """
    result = []
    from_reference = 0
    for word, index in zip(words, reference_index, strict=True):
        if word in lexicon:
            result.append(lexicon[word])
        elif index is not None:
            from_reference += 1
            result.append(
                tuple(p.label for p in utterance.reference_phones if p.word_index == index)
            )
        else:
            result.append(())
    return tuple(result), from_reference
