"""Drop Whisper output that is not speech, and find voiced stretches left without words.

Whisper fills humming and chanting with repetition loops ("should should should …"),
letters from other scripts or IPA (U+10DA, U+0294) and broken bytes (U+FFFD). Both backends map
their payloads to :class:`WhisperSegment` and keep only the words :func:`kept_words`
returns. :func:`find_non_speech_spans` then marks the voiced stretches that have no kept
word, so the reading can say "No words" there instead of quoting junk.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np

from vocal_analyzer.models.transcription import NonSpeechSpan, TranscriptSegment

# Whisper's own decoding thresholds. The backends pass them to the library, which retries a
# window at a higher temperature when it crosses them; a segment that still crosses them
# after the last retry is dropped here.
COMPRESSION_RATIO_THRESHOLD: Final = 2.4
LOGPROB_THRESHOLD: Final = -1.0
NO_SPEECH_THRESHOLD: Final = 0.6

# A voiced gap longer than this splits two stretches, as it splits two transcript rows.
NON_SPEECH_GAP_SECONDS: Final = 1.0
# Shorter wordless stretches (a breathy "mm", a held vowel between sentences) are not marked.
NON_SPEECH_MIN_SECONDS: Final = 2.0

_REPLACEMENT_CHARACTER: Final = "�"
# Unicode script name prefixes, as unicodedata names letters, for the languages whose words
# should be in one script. Any other language accepts a letter of any script.
_LANGUAGE_SCRIPTS: Final[dict[str, str]] = {
    **dict.fromkeys(
        (
            "af",
            "ca",
            "cs",
            "cy",
            "da",
            "de",
            "en",
            "es",
            "et",
            "eu",
            "fi",
            "fr",
            "ga",
            "gl",
            "hr",
            "hu",
            "id",
            "is",
            "it",
            "lt",
            "lv",
            "ms",
            "mt",
            "nl",
            "nn",
            "no",
            "pl",
            "pt",
            "ro",
            "sk",
            "sl",
            "sq",
            "sv",
            "sw",
            "tl",
            "tr",
            "vi",
        ),
        "LATIN",
    ),
    **dict.fromkeys(("be", "bg", "kk", "mk", "ru", "uk"), "CYRILLIC"),
    "el": "GREEK",
    "he": "HEBREW",
    "ka": "GEORGIAN",
    "hy": "ARMENIAN",
}
# The languages Whisper splits into words without spaces (whisper's split_tokens_on_unicode):
# none of their words joins the one before it.
_UNSPACED_LANGUAGES: Final = frozenset(("ja", "lo", "my", "th", "yue", "zh"))
# IPA and phonetic letters carry LATIN names ("LATIN LETTER GLOTTAL STOP", U+0294), but no
# Latin-script language spells a word with them.
_PHONETIC_RANGES: Final = ((0x0250, 0x02AF), (0x1D00, 0x1DBF))


@dataclass(frozen=True)
class WhisperWord:
    """One decoded word; ``probability`` is None when the backend did not report it."""

    text: str
    start: float
    end: float
    probability: float | None = None


@dataclass(frozen=True)
class WhisperSegment:
    """One decoded Whisper segment; a metric is None when the backend did not report it."""

    words: Sequence[WhisperWord]
    compression_ratio: float | None = None
    avg_logprob: float | None = None
    no_speech_prob: float | None = None


def whisper_language(tag: str | None) -> str | None:
    """The Whisper language code for a language tag: its primary subtag ("en-gb" -> "en")."""
    if not tag:
        return None
    return tag.replace("_", "-").split("-", 1)[0].lower()


def is_hallucinated(segment: WhisperSegment) -> bool:
    """A repetition loop, or a window Whisper judged silent and decoded with low confidence."""
    if (
        segment.compression_ratio is not None
        and segment.compression_ratio > COMPRESSION_RATIO_THRESHOLD
    ):
        return True
    return (
        segment.no_speech_prob is not None
        and segment.avg_logprob is not None
        and segment.no_speech_prob > NO_SPEECH_THRESHOLD
        and segment.avg_logprob < LOGPROB_THRESHOLD
    )


def _is_word_letter(char: str, script: str | None) -> bool:
    if not char.isalpha():
        return False
    if script is None:
        return True
    code = ord(char)
    if script == "LATIN" and any(low <= code <= high for low, high in _PHONETIC_RANGES):
        return False
    return unicodedata.name(char, "").startswith(script)


def clean_word(text: str, language: str | None) -> str | None:
    """The word without U+FFFD, or None when no letter of the language's script or digit is left."""
    word = text.replace(_REPLACEMENT_CHARACTER, "").strip()
    script = _LANGUAGE_SCRIPTS.get(language) if language is not None else None
    if any(char.isdigit() or _is_word_letter(char, script) for char in word):
        return word
    return None


def kept_words(
    segments: Iterable[WhisperSegment],
    language: str | None,
    detected_language: str | None = None,
) -> list[TranscriptSegment]:
    """The words of the segments that are not hallucinated, cleaned, timings to 1 ms and
    probabilities to 0.001.

    Whisper starts a new word with a space; a kept word written without one joins the word
    before it when that word, the one Whisper gave just before it, was kept too. In a language
    Whisper writes without spaces (``language``, or else the ``detected_language`` Whisper
    reported) no word joins.
    """
    words: list[TranscriptSegment] = []
    spaced = (language or detected_language) not in _UNSPACED_LANGUAGES
    previous_kept = False
    for segment in segments:
        if is_hallucinated(segment):
            previous_kept = False
            continue
        for word in segment.words:
            text = clean_word(word.text, language)
            if text is not None:
                words.append(
                    TranscriptSegment(
                        text=text,
                        start=round(word.start, 3),
                        end=round(word.end, 3),
                        probability=None
                        if word.probability is None
                        else round(word.probability, 3),
                        joins_previous=spaced and previous_kept and not word.text[:1].isspace(),
                    )
                )
            previous_kept = text is not None
    return words


def find_non_speech_spans(
    voiced_times: np.ndarray,
    words: Sequence[TranscriptSegment],
) -> list[NonSpeechSpan]:
    """Voiced stretches of at least ``NON_SPEECH_MIN_SECONDS`` that no word overlaps.

    ``voiced_times`` is the sorted timestamps of the voiced pitch frames; a gap longer than
    ``NON_SPEECH_GAP_SECONDS`` between two of them splits a stretch.
    """
    spans: list[NonSpeechSpan] = []
    if voiced_times.size == 0:
        return spans
    breaks = np.flatnonzero(np.diff(voiced_times) > NON_SPEECH_GAP_SECONDS)
    starts = np.concatenate(([0], breaks + 1))
    ends = np.concatenate((breaks, [voiced_times.size - 1]))
    for first, last in zip(starts, ends, strict=True):
        start, end = float(voiced_times[first]), float(voiced_times[last])
        if end - start < NON_SPEECH_MIN_SECONDS:
            continue
        if any(word.start <= end and word.end >= start for word in words):
            continue
        spans.append(NonSpeechSpan(start=round(start, 3), end=round(end, 3)))
    return spans
