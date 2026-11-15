"""Vowel boundary agreement with the reference alignment, and per-vowel formant spread.

A candidate vowel is paired with a reference vowel by (reference word, vowel position in the
word), only in words where the candidate's pronunciation has as many vowels as the reference's;
the other words are counted as ``pronunciation_mismatch_words``. A pair is *missed* when the two
intervals do not overlap. A reference vowel is *merged* when one candidate vowel covers at least
half of it and half of another reference vowel.

Spread is the within-speaker, within-vowel SD of 100 * ln F1, 100 * ln F2 and their mean (the
joint shift), in percent, from the app's aligned-vowel measurement at each row's own intervals.
Rows are compared on the (speaker, vowel) groups where every row has ``min_tokens`` tokens.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from benchmarks.phone_aligner.contract import AlignedPhone
from benchmarks.phone_aligner.corpus import Utterance
from benchmarks.phone_aligner.edits import TranscriptVariant
from benchmarks.phone_aligner.lexicon import base, is_vowel, stress

THRESHOLDS_MS = (10, 20, 25, 50)
MERGE_COVER = 0.5
SHORT_VOWEL_S = 0.06


@dataclass(frozen=True)
class Vowel:
    """A vowel interval keyed by its reference word and its position among that word's vowels."""

    word: int
    position: int
    label: str
    start: float
    end: float


def keyed_vowels(
    phones: Iterable[AlignedPhone], reference_index: Sequence[int | None]
) -> list[Vowel]:
    vowels: list[Vowel] = []
    seen: dict[int, int] = {}
    for phone in phones:
        word = reference_index[phone.word_index]
        if word is None or not is_vowel(phone.label):
            continue
        position = seen.get(word, 0)
        seen[word] = position + 1
        vowels.append(Vowel(word, position, phone.label, phone.start, phone.end))
    return vowels


def reference_vowels(utterance: Utterance) -> list[Vowel]:
    phones = [
        AlignedPhone(p.label, p.start, p.end, p.word_index) for p in utterance.reference_phones
    ]
    return keyed_vowels(phones, range(len(utterance.words)))


def _overlap(a: Vowel, b: Vowel) -> float:
    return max(0.0, min(a.end, b.end) - max(a.start, b.start))


@dataclass
class BoundaryTally:
    onset_ms: list[float]
    offset_ms: list[float]
    missed: int = 0
    merged: int = 0
    reference_vowels: int = 0
    mismatch_words: int = 0

    @classmethod
    def empty(cls) -> BoundaryTally:
        return cls([], [])

    def add(self, reference: list[Vowel], candidate: list[Vowel], words: set[int]) -> None:
        """Tally the reference vowels of ``words`` against ``candidate``."""
        reference = [v for v in reference if v.word in words]
        candidate = [v for v in candidate if v.word in words]
        counts_ref = _count_by_word(reference)
        counts_cand = _count_by_word(candidate)
        comparable = {w for w in words if counts_ref.get(w, 0) == counts_cand.get(w, 0)}
        self.mismatch_words += len({w for w in words if w in counts_ref} - comparable)
        by_key = {(v.word, v.position): v for v in candidate}
        compared = [v for v in reference if v.word in comparable]
        self.reference_vowels += len(compared)
        for ref in compared:
            cand = by_key[(ref.word, ref.position)]
            self.onset_ms.append(round(abs(cand.start - ref.start) * 1000, 3))
            self.offset_ms.append(round(abs(cand.end - ref.end) * 1000, 3))
            self.missed += _overlap(ref, cand) == 0.0
        merged: set[tuple[int, int]] = set()
        for cand in candidate:
            covered = [r for r in compared if _overlap(cand, r) >= MERGE_COVER * (r.end - r.start)]
            if len(covered) >= 2:
                merged.update((r.word, r.position) for r in covered)
        self.merged += len(merged)

    def summary(self) -> dict[str, object]:
        pairs = len(self.onset_ms)
        return {
            "vowels": self.reference_vowels,
            "pronunciation_mismatch_words": self.mismatch_words,
            "missed_share": _share(self.missed, pairs),
            "merged_share": _share(self.merged, self.reference_vowels),
            "onset": boundary_summary(self.onset_ms),
            "offset": boundary_summary(self.offset_ms),
        }


def _count_by_word(vowels: Iterable[Vowel]) -> dict[int, int]:
    counts: dict[int, int] = {}
    for vowel in vowels:
        counts[vowel.word] = counts.get(vowel.word, 0) + 1
    return counts


def _share(part: int, whole: int) -> float | None:
    return round(part / whole, 4) if whole else None


def boundary_summary(errors_ms: Sequence[float]) -> dict[str, float | None]:
    """Share of absolute errors within each threshold, and the median, in ms."""
    result: dict[str, float | None] = {
        f"within_{limit}ms": _share(sum(e <= limit for e in errors_ms), len(errors_ms))
        for limit in THRESHOLDS_MS
    }
    result["median_abs_ms"] = round(statistics.median(errors_ms), 1) if errors_ms else None
    return result


def scored_words(utterance: Utterance, variant: TranscriptVariant) -> dict[str, set[int]]:
    """Reference words scored for a variant: all kept words, and for an edit its neighbours."""
    kept = {i for i in variant.reference_index if i is not None}
    if variant.kind == "substitute":
        kept.discard(variant.edit_at)
    groups = {"all": kept}
    if variant.edit_at is not None:
        at = variant.edit_at
        neighbours = {at - 1, at + 1} if variant.kind != "insert" else {at - 1, at}
        groups["next_to_edit"] = neighbours & kept
    return groups


@dataclass(frozen=True)
class Token:
    speaker: str
    vowel: str
    stress: int | None
    duration_s: float
    f1: float
    f2: float


def spread(rows: dict[str, list[Token]], *, min_tokens: int) -> dict[str, dict[str, object]]:
    """Median within-group SD per row for ``all`` tokens and ``stressed_60ms`` tokens."""
    subsets = {
        "all": lambda t: True,
        "stressed_60ms": lambda t: t.stress == 1 and t.duration_s >= SHORT_VOWEL_S,
    }
    result: dict[str, dict[str, object]] = {name: {} for name in rows}
    for subset, keep in subsets.items():
        grouped = {name: _groups([t for t in tokens if keep(t)]) for name, tokens in rows.items()}
        common = (
            set.intersection(
                *(
                    {key for key, group in groups.items() if len(group) >= min_tokens}
                    for groups in grouped.values()
                )
            )
            if grouped
            else set()
        )
        for name, groups in grouped.items():
            result[name][subset] = {
                "groups": len(common),
                "tokens": sum(len(groups[key]) for key in common),
                **{
                    f"{measure}_sd_pct": _median_sd([groups[key] for key in common], measure)
                    for measure in ("f1", "f2", "joint")
                },
            }
    return result


def _groups(tokens: Iterable[Token]) -> dict[tuple[str, str], list[Token]]:
    groups: dict[tuple[str, str], list[Token]] = {}
    for token in tokens:
        groups.setdefault((token.speaker, token.vowel), []).append(token)
    return groups


def _median_sd(groups: list[list[Token]], measure: str) -> float | None:
    def value(token: Token) -> float:
        f1, f2 = 100 * math.log(token.f1), 100 * math.log(token.f2)
        return {"f1": f1, "f2": f2, "joint": (f1 + f2) / 2}[measure]

    sds = [statistics.stdev(value(t) for t in group) for group in groups]
    return round(statistics.median(sds), 2) if sds else None


def tokens_for(
    speaker: str, vowels: Sequence[Vowel], formants: Sequence[tuple[float, float] | None]
) -> list[Token]:
    """Tokens of the vowels the formant measurement kept (``None`` marks a rejected vowel)."""
    return [
        Token(speaker, base(v.label), stress(v.label), v.end - v.start, *measured)
        for v, measured in zip(vowels, formants, strict=True)
        if measured is not None
    ]
