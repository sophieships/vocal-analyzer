"""Dictionary pronunciations of transcript words, shared by every phone-level aligner.

The lexicon is the CMU Pronouncing Dictionary (BSD-2-Clause) at a pinned revision: ARPAbet
phones with a stress digit on each vowel (``AH0`` unstressed, ``AH1`` primary, ``AH2``
secondary). Each word gets CMUdict's first pronunciation, so every backend labels its vowels
from the same text and a vowel's class comes from the dictionary, never from measured formants.
A word CMUdict lacks gets no phones; an aligner gives it time but no phone intervals.

The file lives in the model cache beside the aligner model
(``<cache>/cmudict/<revision>/cmudict.dict``); this module reads it and checks its digest, and
the caller downloads it.
"""

from __future__ import annotations

import string
from collections.abc import Sequence
from pathlib import Path
from typing import Final

from vocal_analyzer.engine.neural.cache import resolve_model_path
from vocal_analyzer.engine.neural.manifest import NeuralModelManifest, verify_sha256
from vocal_analyzer.models.results import VowelClassName

CMUDICT_REVISION: Final = "74790861f652b15e4ac49015a90074ad62a27690"
CMUDICT_URL: Final = (
    f"https://raw.githubusercontent.com/cmusphinx/cmudict/{CMUDICT_REVISION}/cmudict.dict"
)
CMUDICT_MANIFEST: Final = NeuralModelManifest(
    name="cmudict",
    version=CMUDICT_REVISION[:7],
    filename="cmudict.dict",
    sha256="81917843c7f44ce2b094ac63873c2c7a4cf802040792c455ba3ca406891c3d22",
    description="CMU Pronouncing Dictionary, 135k words, ARPAbet with stress (3.6 MB).",
)

Lexicon = dict[str, tuple[str, ...]]
Pronunciations = tuple[tuple[str, ...], ...]

# The class of each ARPAbet vowel in the app's six vowel classes. A diphthong takes the class
# of its first element: AY and AW start open, OY starts mid-back.
ARPABET_VOWEL_CLASSES: Final[dict[str, VowelClassName]] = {
    "IY": "close-front",
    "IH": "close-front",
    "EY": "mid-front",
    "EH": "mid-front",
    "AE": "open",
    "AA": "open",
    "AY": "open",
    "AW": "open",
    "AO": "mid-back",
    "OW": "mid-back",
    "OY": "mid-back",
    "UH": "close-back",
    "UW": "close-back",
    "AH": "mid-central",
    "ER": "mid-central",
}
VOWELS: Final = frozenset(ARPABET_VOWEL_CLASSES)

# Punctuation stripped from a word's edges before lookup; the apostrophe is kept first so
# "'cause" and "don't" match their own entries.
# Also curly quotes, ellipsis, en and em dash.
_EDGE_PUNCTUATION: Final = (
    string.punctuation.replace("'", "") + "\u201c\u201d\u2018\u2019\u2026\u2013\u2014"
)


def base(label: str) -> str:
    """ARPAbet label without its stress digit: ``AH0`` -> ``AH``."""
    return label.rstrip("012")


def stress(label: str) -> int | None:
    """The stress digit of a vowel label, or None for a consonant."""
    return int(label[-1]) if label[-1:].isdigit() else None


def is_vowel(label: str) -> bool:
    return base(label) in VOWELS


def vowel_class(label: str) -> VowelClassName | None:
    """The vowel class of an ARPAbet vowel label, or None for a consonant."""
    return ARPABET_VOWEL_CLASSES.get(base(label))


def parse(text: str) -> Lexicon:
    """First pronunciation of every word; ``word(2)`` alternatives and ``#`` comments dropped."""
    lexicon: Lexicon = {}
    for line in text.splitlines():
        entry = line.split("#", 1)[0].split()
        if len(entry) >= 2 and "(" not in entry[0]:
            lexicon.setdefault(entry[0], tuple(entry[1:]))
    return lexicon


def lexicon_path(cache_dir: Path | None = None) -> Path:
    """Where the pinned CMUdict lives in the model cache (``cache_dir`` overrides the root)."""
    manifest = CMUDICT_MANIFEST
    return resolve_model_path(
        manifest.name, manifest.version, manifest.filename, cache_dir=cache_dir
    )


def load_lexicon(cache_dir: Path | None = None) -> Lexicon:
    """Read the cached CMUdict after checking its digest.

    Raises ``FileNotFoundError`` when it was never downloaded and ``ModelIntegrityError`` when
    the file differs from the pinned revision.
    """
    path = lexicon_path(cache_dir)
    verify_sha256(path, CMUDICT_MANIFEST)
    return parse(path.read_text(encoding="utf-8"))


def _lookup(word: str, lexicon: Lexicon) -> tuple[str, ...] | None:
    key = word.lower().replace("\u2019", "'").strip(_EDGE_PUNCTUATION)
    for candidate in (key, key.strip("'")):
        if candidate in lexicon:
            return lexicon[candidate]
    parts = [part for part in key.split("-") if part]
    if len(parts) > 1:
        # "re-enter" is "reenter"; its parts alone would give the note "re" (R EY1).
        joined = "".join(parts)
        if joined in lexicon:
            return lexicon[joined]
        if all(part in lexicon for part in parts):
            return tuple(phone for part in parts for phone in lexicon[part])
    return None


def pronounce(words: Sequence[str], lexicon: Lexicon) -> Pronunciations:
    """The dictionary phones of each word, ``()`` for a word the dictionary lacks.

    Case, edge punctuation and curly apostrophes are ignored. A hyphenated word the dictionary
    lacks takes the entry of the same letters without hyphens, and without one the
    concatenation of its parts when every part is in the dictionary.
    """
    return tuple(_lookup(word, lexicon) or () for word in words)


__all__ = [
    "ARPABET_VOWEL_CLASSES",
    "CMUDICT_MANIFEST",
    "CMUDICT_REVISION",
    "CMUDICT_URL",
    "VOWELS",
    "Lexicon",
    "Pronunciations",
    "base",
    "is_vowel",
    "lexicon_path",
    "load_lexicon",
    "parse",
    "pronounce",
    "stress",
    "vowel_class",
]
