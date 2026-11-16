import math
from pathlib import Path

from benchmarks.phone_aligner.contract import proportional_phones
from benchmarks.phone_aligner.corpus import ReferencePhone, Utterance
from benchmarks.phone_aligner.edits import TranscriptVariant, variants
from benchmarks.phone_aligner.lexicon import pronounce
from benchmarks.phone_aligner.scoring import BoundaryTally, Token, Vowel, scored_words, spread
from vocal_analyzer.engine.pronunciation import parse
from vocal_analyzer.models.transcription import TranscriptSegment


def test_proportional_phones_share_each_word_equally() -> None:
    words = [TranscriptSegment("cat", 1.0, 1.3), TranscriptSegment("zzz", 1.3, 1.5)]
    phones = proportional_phones(words, [("K", "AE1", "T"), ()], [0.5, None])
    assert [(p.label, p.start, p.end, p.word_index, p.confidence) for p in phones] == [
        ("K", 1.0, 1.1, 0, 0.5),
        ("AE1", 1.1, 1.2, 0, 0.5),
        ("T", 1.2, 1.3, 0, 0.5),
    ]


def test_lexicon_keeps_the_first_pronunciation_and_drops_comments() -> None:
    text = "the DH AH0\nthe(2) DH AH1\nzoo Z UW1 # a comment\n"
    assert parse(text) == {"the": ("DH", "AH0"), "zoo": ("Z", "UW1")}


def _utterance(words: tuple[str, ...], phones: tuple[ReferencePhone, ...]) -> Utterance:
    return Utterance("u", "s", Path("u.flac"), 1.0, words, (), phones)


def test_a_word_outside_cmudict_borrows_the_reference_phones() -> None:
    lexicon = {"the": ("DH", "AH0"), "zoo": ("Z", "UW1")}
    reference = (ReferencePhone("K", 0.2, 0.3, 1), ReferencePhone("UW1", 0.3, 0.4, 1))
    utterance = _utterance(("the", "qux", "zoo"), reference)
    clean = TranscriptVariant("clean", utterance.words, (0, 1, 2))
    assert pronounce(clean, lexicon, utterance) == (
        (("DH", "AH0"), ("K", "UW1"), ("Z", "UW1")),
        1,
    )


def test_the_unknown_variant_leaves_the_word_at_the_edit_without_phones() -> None:
    lexicon = {"the": ("DH", "AH0"), "zoo": ("Z", "UW1"), "is": ("IH1", "Z")}
    utterance = _utterance(("the", "zoo", "is", "the"), ())
    unknown = TranscriptVariant("unknown", utterance.words, (0, 1, 2, 3), 1)
    assert pronounce(unknown, lexicon, utterance) == (
        (("DH", "AH0"), (), ("IH1", "Z"), ("DH", "AH0")),
        0,
    )


def test_variants_edit_one_word_at_the_hashed_position() -> None:
    words = ("w0", "w1", "w2", "w3", "w4")
    found = {v.kind: (v.words, v.reference_index, v.edit_at) for v in variants("x", words)}
    assert found == {
        "clean": (words, (0, 1, 2, 3, 4), None),
        "substitute": (("w0", "w1", "w2", "garden", "w4"), (0, 1, 2, None, 4), 3),
        "delete": (("w0", "w1", "w2", "w4"), (0, 1, 2, 4), 3),
        "insert": (("w0", "w1", "w2", "garden", "w3", "w4"), (0, 1, 2, None, 3, 4), 3),
        "unknown": (words, (0, 1, 2, 3, 4), 3),
    }


def test_short_transcripts_are_not_edited() -> None:
    assert [v.kind for v in variants("x", ("a", "b", "c"))] == ["clean"]


def test_boundary_tally_counts_errors_merges_and_pronunciation_mismatches() -> None:
    reference = [
        Vowel(0, 0, "AH0", 0.10, 0.20),
        Vowel(1, 0, "IY1", 0.30, 0.40),
        Vowel(1, 1, "EH1", 0.40, 0.50),
        Vowel(2, 0, "AA1", 0.60, 0.70),
        Vowel(3, 0, "UW1", 0.70, 0.80),
    ]
    candidate = [
        Vowel(0, 0, "AH0", 0.11, 0.22),
        Vowel(1, 0, "IY1", 0.30, 0.48),
        Vowel(1, 1, "EH1", 0.48, 0.50),
        Vowel(2, 0, "AA1", 0.60, 0.65),
        Vowel(2, 1, "AH0", 0.65, 0.70),
        Vowel(3, 0, "UW1", 0.90, 1.00),
    ]
    tally = BoundaryTally.empty()
    tally.add(reference, candidate, {0, 1, 2, 3})
    summary = tally.summary()
    assert summary["vowels"] == 4
    assert summary["pronunciation_mismatch_words"] == 1
    assert summary["missed_share"] == 0.25
    assert summary["merged_share"] == 0.5
    assert summary["onset"] == {
        "within_10ms": 0.5,
        "within_20ms": 0.5,
        "within_25ms": 0.5,
        "within_50ms": 0.5,
        "median_abs_ms": 45.0,
    }
    assert summary["offset"]["within_20ms"] == 0.5
    assert summary["offset"]["median_abs_ms"] == 50.0


def test_a_candidate_vowel_that_only_touches_its_reference_is_missed() -> None:
    tally = BoundaryTally.empty()
    tally.add([Vowel(0, 0, "IY1", 0.25, 0.5)], [Vowel(0, 0, "IY1", 0.5, 0.75)], {0})
    assert tally.summary()["missed_share"] == 1.0


def test_a_candidate_covering_exactly_half_of_two_reference_vowels_merges_them() -> None:
    reference = [Vowel(0, 0, "IY1", 0.0, 0.5), Vowel(0, 1, "EH1", 0.5, 1.0)]
    candidate = [Vowel(0, 0, "IY1", 0.25, 0.75), Vowel(0, 1, "EH1", 0.75, 1.0)]
    tally = BoundaryTally.empty()
    tally.add(reference, candidate, {0})
    assert tally.summary()["merged_share"] == 1.0


def test_the_words_next_to_an_edit_are_its_two_neighbours() -> None:
    kept = (0, 1, 2, 3, 4, 5, 6)
    substitute = TranscriptVariant("substitute", ("w",) * 7, (0, 1, 2, None, 4, 5, 6), 3)
    delete = TranscriptVariant("delete", ("w",) * 6, (0, 1, 2, 4, 5, 6), 3)
    insert = TranscriptVariant("insert", ("w",) * 8, (0, 1, 2, None, 3, 4, 5, 6), 3)
    unknown = TranscriptVariant("unknown", ("w",) * 7, kept, 3)
    clean = TranscriptVariant("clean", ("w",) * 7, kept)
    assert scored_words(substitute) == {"all": {0, 1, 2, 4, 5, 6}, "next_to_edit": {2, 4}}
    assert scored_words(delete) == {"all": {0, 1, 2, 4, 5, 6}, "next_to_edit": {2, 4}}
    assert scored_words(insert) == {"all": set(kept), "next_to_edit": {2, 3}}
    assert scored_words(unknown) == {"all": {0, 1, 2, 4, 5, 6}, "next_to_edit": {2, 4}}
    assert scored_words(clean) == {"all": set(kept)}


def _token(vowel: str, log_f1: float, log_f2: float) -> Token:
    return Token("s1", vowel, 1, 0.08, math.exp(log_f1 / 100), math.exp(log_f2 / 100))


def test_spread_compares_rows_on_groups_every_row_fills() -> None:
    rows = {
        "a": [_token("IY", 0, 0), _token("IY", 2, 0), *[_token("AE", k, k) for k in range(3)]],
        "b": [_token("IY", 1, 1), _token("IY", 1, 1)],
    }
    result = spread(rows, min_tokens=2)
    assert result["a"]["all"] == {
        "groups": 1,
        "tokens": 2,
        "f1_sd_pct": 1.41,
        "f2_sd_pct": 0.0,
        "joint_sd_pct": 0.71,
    }
    assert result["b"]["stressed_60ms"]["joint_sd_pct"] == 0.0
