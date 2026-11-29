"""Pronunciations from the engine's lexicon step (CMUdict, BSD-2-Clause) for each candidate.

Every candidate is forced with the same pronunciation of each word: the engine's
``pronunciation.pronounce`` (CMUdict's first entry), or, for a word CMUdict lacks, the reference
alignment's phones for that word token (counted in the report as ``reference_pronunciations``).
The ``unknown`` transcript variant instead leaves one word without phones, as the app has no
reference to borrow from. The vowel label of every interval therefore comes from the text,
never from measured formants.
"""

from __future__ import annotations

from benchmarks.models import ArchiveSpec
from benchmarks.phone_aligner.corpus import Utterance, fetch
from benchmarks.phone_aligner.edits import TranscriptVariant
from vocal_analyzer.benchmark_reader.paths import CACHE_DIR
from vocal_analyzer.engine import pronunciation
from vocal_analyzer.engine.pronunciation import CMUDICT_MANIFEST, CMUDICT_URL, Lexicon

MODEL_CACHE = CACHE_DIR / "models"

CMUDICT = ArchiveSpec(
    key="cmudict",
    url=CMUDICT_URL,
    format="pinned_http_files",
    expected_digest=CMUDICT_MANIFEST.sha256,
    license_spdx="BSD-2-Clause",
    commercial_use=True,
    redistribution="attribution",
    note=CMUDICT_MANIFEST.description,
)


def load() -> Lexicon:
    fetch(CMUDICT, pronunciation.lexicon_path(MODEL_CACHE))
    return pronunciation.load_lexicon(MODEL_CACHE)


def pronounce(
    variant: TranscriptVariant, lexicon: Lexicon, utterance: Utterance
) -> tuple[tuple[tuple[str, ...], ...], int]:
    """Phones for each of the variant's words and how many came from the reference alignment.

    A word the edit simulation put in (``reference_index`` None) that CMUdict lacks gets no
    phones, and so does the word at the edit of an ``unknown`` variant.
    """
    result: list[tuple[str, ...]] = []
    from_reference = 0
    found = pronunciation.pronounce(variant.words, lexicon)
    for position, (phones, index) in enumerate(zip(found, variant.reference_index, strict=True)):
        if variant.kind == "unknown" and position == variant.edit_at:
            result.append(())
        elif phones or index is None:
            result.append(phones)
        else:
            from_reference += 1
            result.append(
                tuple(p.label for p in utterance.reference_phones if p.word_index == index)
            )
    return tuple(result), from_reference
