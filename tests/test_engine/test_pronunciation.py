import pytest

from vocal_analyzer.engine.neural.manifest import ModelIntegrityError
from vocal_analyzer.engine.pronunciation import lexicon_path, load_lexicon, parse, pronounce

_LEXICON = parse(
    "hello HH AH0 L OW1\n"
    "hello(2) HH EH0 L OW1\n"
    "don't D OW1 N T # a comment\n"
    "well W EH1 L\n"
    "known N OW1 N\n"
    "re R EY1\n"
    "enter EH1 N T ER0\n"
    "reenter R IY0 IH1 N T ER0\n"
)


def test_a_known_word_gets_its_first_dictionary_pronunciation() -> None:
    assert pronounce(["Hello,"], _LEXICON) == (("HH", "AH0", "L", "OW1"),)


def test_a_word_outside_the_dictionary_gets_no_phones() -> None:
    assert pronounce(["hello", "zzyzx"], _LEXICON) == (("HH", "AH0", "L", "OW1"), ())


def test_curly_apostrophes_and_hyphenated_words_find_their_entries() -> None:
    assert pronounce(["Don’t", "well-known"], _LEXICON) == (  # noqa: RUF001
        ("D", "OW1", "N", "T"),
        ("W", "EH1", "L", "N", "OW1", "N"),
    )


def test_a_hyphenated_word_prefers_the_entry_spelled_without_the_hyphen() -> None:
    assert pronounce(["re-enter"], _LEXICON) == (("R", "IY0", "IH1", "N", "T", "ER0"),)


def test_a_lexicon_file_that_differs_from_the_pinned_revision_is_refused(tmp_path) -> None:
    path = lexicon_path(tmp_path)
    path.parent.mkdir(parents=True)
    path.write_text("hello HH AH0 L OW1\n")
    with pytest.raises(ModelIntegrityError):
        load_lexicon(tmp_path)
