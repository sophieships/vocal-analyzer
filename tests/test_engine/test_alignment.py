"""Tests for optional transcript/forced-alignment backends."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import cast

import pytest

from vocal_analyzer.engine.alignment import (
    AlignmentBackendError,
    AlignmentBackendName,
    AlignmentRequest,
    AlignmentUnavailableError,
    MontrealForcedAlignerBackend,
    MontrealForcedAlignerConfig,
    TranscriptSegmentAlignmentBackend,
    align_transcript,
    build_alignment_data,
    get_alignment_backend,
    parse_mfa_textgrid_words,
)
from vocal_analyzer.models.timeline import AlignedVowelSegment, PhoneSegment
from vocal_analyzer.models.transcription import TranscriptResult, TranscriptSegment


def _transcript() -> TranscriptResult:
    return TranscriptResult(
        full_text="sip zoo",
        segments=[
            TranscriptSegment(text="sip", start=0.1, end=0.4),
            TranscriptSegment(text="zoo", start=0.5, end=0.9),
        ],
        model_name="tiny",
        vowel_formants=[],
    )


def test_transcript_alignment_backend_returns_existing_segments() -> None:
    transcript = _transcript()
    backend = TranscriptSegmentAlignmentBackend()

    result = backend.align(
        AlignmentRequest(
            audio_path=Path("sample.wav"),
            transcript=transcript,
            language="en",
        )
    )

    assert backend.is_available() is True
    assert result.backend_name == "transcript"
    assert result.language == "en"
    assert list(result.word_segments) == transcript.segments
    assert result.metadata == {
        "source": "transcript_segments",
        "transcript_model": "tiny",
    }
    with pytest.raises(TypeError):
        result.metadata["source"] = "mutated"  # type: ignore[index]


def test_transcript_alignment_backend_requires_transcript() -> None:
    with pytest.raises(AlignmentUnavailableError, match="Transcript alignment"):
        TranscriptSegmentAlignmentBackend().align(
            AlignmentRequest(audio_path=Path("a.wav"), transcript=None)  # type: ignore[arg-type]
        )


def test_align_transcript_factory_uses_transcript_backend() -> None:
    transcript = _transcript()

    result = align_transcript(Path("sample.wav"), transcript, backend="transcript")

    assert result.word_segments == tuple(transcript.segments)


def test_build_alignment_data_uses_transcript_words_as_fallback() -> None:
    data = build_alignment_data(
        transcript=_transcript(),
        requested_backend=" MFA ",
        language="en",
    )

    assert data.backend_name == "transcript"
    assert data.requested_backend == "mfa"
    assert data.word_status.state == "available"
    assert data.word_status.reason == "transcript_backend_fallback"
    assert data.word_status.message is not None
    assert [segment.text for segment in data.word_segments] == ["sip", "zoo"]
    assert data.phone_status.state == "unavailable"
    assert data.phone_status.reason == "alignment_backend_unavailable"
    assert data.vowel_status.reason == "alignment_backend_unavailable"


def test_build_alignment_data_rejects_unknown_requested_backend() -> None:
    with pytest.raises(ValueError, match="Unsupported requested alignment backend"):
        build_alignment_data(transcript=_transcript(), requested_backend="ctc")


def test_build_alignment_data_transcript_default_marks_phone_model_unavailable() -> None:
    data = build_alignment_data(transcript=_transcript(), requested_backend="transcript")

    assert data.phone_status.state == "unavailable"
    assert data.phone_status.reason == "phone_model_unavailable"
    assert data.vowel_status.reason == "phone_model_unavailable"


def test_build_alignment_data_marks_no_transcript_unavailable() -> None:
    data = build_alignment_data(transcript=None, requested_backend="transcript")

    assert data.backend_name is None
    assert data.word_segments == []
    assert data.word_status.state == "unavailable"
    assert data.word_status.reason == "transcript_unavailable"
    assert data.phone_status.reason == "transcript_unavailable"
    assert data.vowel_status.reason == "transcript_unavailable"


def test_build_alignment_data_marks_unsupported_phone_vowel_language() -> None:
    data = build_alignment_data(transcript=_transcript(), language="fr")

    assert data.word_status.state == "available"
    assert data.phone_status.state == "unavailable"
    assert data.phone_status.reason == "unsupported_language"
    assert data.vowel_status.reason == "unsupported_language"


def test_build_alignment_data_preserves_phone_and_vowel_segments() -> None:
    transcript = _transcript()
    result = TranscriptSegmentAlignmentBackend().align(
        AlignmentRequest(audio_path=Path("sample.wav"), transcript=transcript)
    )
    enriched = type(result)(
        backend_name=result.backend_name,
        word_segments=result.word_segments,
        phone_segments=(PhoneSegment(label="S", start=0.1, end=0.2),),
        vowel_segments=(
            AlignedVowelSegment(
                label="IH",
                start=0.2,
                end=0.3,
                vowel_class="close-front",
            ),
        ),
        language="en",
    )

    data = build_alignment_data(
        transcript=transcript,
        alignment_result=enriched,
        requested_backend="mfa",
    )

    assert data.backend_name == "transcript"
    assert data.phone_status.state == "available"
    assert data.vowel_status.state == "available"
    assert data.phone_segments[0].label == "S"
    assert data.vowel_segments[0].vowel_class == "close-front"


def test_get_alignment_backend_requires_mfa_config() -> None:
    with pytest.raises(AlignmentUnavailableError, match="MFA alignment requires"):
        get_alignment_backend("mfa")


def test_get_alignment_backend_rejects_unknown_backend() -> None:
    with pytest.raises(AssertionError, match="Expected code to be unreachable"):
        get_alignment_backend(cast(AlignmentBackendName, "gentle-force"))


def test_mfa_backend_reports_missing_command(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dictionary = tmp_path / "dictionary.dict"
    acoustic_model = tmp_path / "english.zip"
    dictionary.write_text("SIP S IH P\n", encoding="utf-8")
    acoustic_model.write_text("placeholder", encoding="utf-8")
    monkeypatch.setattr("vocal_analyzer.engine.alignment.shutil.which", lambda _: None)
    backend = MontrealForcedAlignerBackend(
        MontrealForcedAlignerConfig(
            dictionary_path=dictionary,
            acoustic_model_path=acoustic_model,
        )
    )

    assert backend.is_available() is False
    with pytest.raises(AlignmentUnavailableError, match="not installed"):
        backend.align(
            AlignmentRequest(audio_path=tmp_path / "sample.wav", transcript=_transcript())
        )


def test_mfa_backend_reports_missing_models(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "vocal_analyzer.engine.alignment.shutil.which",
        lambda command: f"/usr/bin/{command}",
    )
    backend = MontrealForcedAlignerBackend(
        MontrealForcedAlignerConfig(
            dictionary_path=tmp_path / "missing.dict",
            acoustic_model_path=tmp_path / "missing.zip",
        )
    )

    assert backend.is_available() is True
    with pytest.raises(AlignmentUnavailableError, match="missing"):
        backend.align(
            AlignmentRequest(audio_path=tmp_path / "sample.wav", transcript=_transcript())
        )


def test_mfa_backend_rejects_unsupported_audio_extension(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    audio = tmp_path / "sample.mp3"
    dictionary = tmp_path / "dictionary.dict"
    acoustic_model = tmp_path / "english.zip"
    audio.write_bytes(b"fake mp3")
    dictionary.write_text("SIP S IH P\n", encoding="utf-8")
    acoustic_model.write_text("placeholder", encoding="utf-8")
    monkeypatch.setattr(
        "vocal_analyzer.engine.alignment.shutil.which",
        lambda command: f"/usr/bin/{command}",
    )
    backend = MontrealForcedAlignerBackend(
        MontrealForcedAlignerConfig(
            dictionary_path=dictionary,
            acoustic_model_path=acoustic_model,
        )
    )

    with pytest.raises(AlignmentUnavailableError, match="WAV or FLAC"):
        backend.align(AlignmentRequest(audio_path=audio, transcript=_transcript()))


def test_mfa_backend_accepts_uppercase_wav_extension(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    audio = tmp_path / "sample.WAV"
    dictionary = tmp_path / "dictionary.dict"
    acoustic_model = tmp_path / "english.zip"
    audio.write_bytes(b"fake wav")
    dictionary.write_text("SIP S IH P\n", encoding="utf-8")
    acoustic_model.write_text("placeholder", encoding="utf-8")
    monkeypatch.setattr(
        "vocal_analyzer.engine.alignment.shutil.which",
        lambda command: f"/usr/bin/{command}",
    )

    def runner(command: list[str]) -> subprocess.CompletedProcess[str]:
        output_dir = Path(command[5])
        output_dir.joinpath("sample.TextGrid").write_text(
            """
File type = "ooTextFile"
Object class = "TextGrid"

item [1]:
    class = "IntervalTier"
    name = "words"
    intervals [1]:
        xmin = 0.12
        xmax = 0.34
        text = "sip"
""",
            encoding="utf-8",
        )
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    backend = MontrealForcedAlignerBackend(
        MontrealForcedAlignerConfig(
            dictionary_path=dictionary,
            acoustic_model_path=acoustic_model,
        ),
        runner=runner,
    )

    result = backend.align(AlignmentRequest(audio_path=audio, transcript=_transcript()))

    assert result.word_segments == (TranscriptSegment(text="sip", start=0.12, end=0.34),)


def test_mfa_backend_requires_transcript(tmp_path: Path) -> None:
    backend = MontrealForcedAlignerBackend(
        MontrealForcedAlignerConfig(
            dictionary_path=tmp_path / "dictionary.dict",
            acoustic_model_path=tmp_path / "english.zip",
        )
    )

    with pytest.raises(AlignmentUnavailableError, match="requires a transcript"):
        backend.align(
            AlignmentRequest(
                audio_path=tmp_path / "sample.wav",
                transcript=None,  # type: ignore[arg-type]
            )
        )


def test_mfa_backend_rejects_empty_transcript(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    audio = tmp_path / "sample.wav"
    dictionary = tmp_path / "dictionary.dict"
    acoustic_model = tmp_path / "english.zip"
    audio.write_bytes(b"fake wav")
    dictionary.write_text("SIP S IH P\n", encoding="utf-8")
    acoustic_model.write_text("placeholder", encoding="utf-8")
    monkeypatch.setattr(
        "vocal_analyzer.engine.alignment.shutil.which",
        lambda command: f"/usr/bin/{command}",
    )
    backend = MontrealForcedAlignerBackend(
        MontrealForcedAlignerConfig(
            dictionary_path=dictionary,
            acoustic_model_path=acoustic_model,
        )
    )

    with pytest.raises(AlignmentUnavailableError, match="non-empty transcript"):
        backend.align(
            AlignmentRequest(
                audio_path=audio,
                transcript=TranscriptResult(
                    full_text=" ",
                    segments=[],
                    model_name="tiny",
                    vowel_formants=[],
                ),
            )
        )


def test_parse_mfa_textgrid_words_reads_word_tier(tmp_path: Path) -> None:
    textgrid = tmp_path / "sample.TextGrid"
    textgrid.write_text(
        """
File type = "ooTextFile"
Object class = "TextGrid"

item [1]:
    class = "IntervalTier"
    name = "phones"
    intervals [1]:
        xmin = 0
        xmax = 0.1
        text = "S"
item [2]:
    class = "IntervalTier"
    name = "words"
    intervals [1]:
        xmin = 0
        xmax = 0.1
        text = ""
    intervals [2]:
        xmin = 0.1
        xmax = 0.4256
        text = "sip"
    intervals [3]:
        xmin = 0.4256
        xmax = 0.5
        text = "sil"
    intervals [4]:
        xmin = 0.5
        xmax = 0.9
        text = "zoo"
""",
        encoding="utf-8",
    )

    words = parse_mfa_textgrid_words(textgrid)

    assert words == [
        TranscriptSegment(text="sip", start=0.1, end=0.426),
        TranscriptSegment(text="zoo", start=0.5, end=0.9),
    ]


def test_parse_mfa_textgrid_words_reads_singular_word_tier_and_escaped_quotes(
    tmp_path: Path,
) -> None:
    textgrid = tmp_path / "sample.TextGrid"
    textgrid.write_text(
        """
File type = "ooTextFile"
Object class = "TextGrid"

item [1]:
    class = "IntervalTier"
    name = "word"
    intervals [1]:
        xmin = 0.2
        xmax = 0.7
        text = "she""s"
""",
        encoding="utf-8",
    )

    assert parse_mfa_textgrid_words(textgrid) == [
        TranscriptSegment(text='she"s', start=0.2, end=0.7)
    ]


def test_parse_mfa_textgrid_words_rejects_missing_word_tier(tmp_path: Path) -> None:
    textgrid = tmp_path / "sample.TextGrid"
    textgrid.write_text(
        """
File type = "ooTextFile"
Object class = "TextGrid"

item [1]:
    class = "IntervalTier"
    name = "phones"
    intervals [1]:
        xmin = 0
        xmax = 0.1
        text = "S"
""",
        encoding="utf-8",
    )

    with pytest.raises(AlignmentBackendError, match="No word tier"):
        parse_mfa_textgrid_words(textgrid)


def test_parse_mfa_textgrid_words_rejects_empty_word_tier(tmp_path: Path) -> None:
    textgrid = tmp_path / "sample.TextGrid"
    textgrid.write_text(
        """
File type = "ooTextFile"
Object class = "TextGrid"

item [1]:
    class = "IntervalTier"
    name = "words"
    intervals [1]:
        xmin = 0
        xmax = 0.1
        text = "sil"
""",
        encoding="utf-8",
    )

    with pytest.raises(AlignmentBackendError, match="did not contain"):
        parse_mfa_textgrid_words(textgrid)


def test_parse_mfa_textgrid_words_wraps_read_errors(tmp_path: Path) -> None:
    with pytest.raises(AlignmentBackendError, match="Failed to read"):
        parse_mfa_textgrid_words(tmp_path / "missing.TextGrid")


def test_mfa_backend_runs_cli_and_parses_textgrid(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    audio = tmp_path / "sample.wav"
    dictionary = tmp_path / "dictionary.dict"
    acoustic_model = tmp_path / "english.zip"
    audio.write_bytes(b"fake wav")
    dictionary.write_text("SIP S IH P\n", encoding="utf-8")
    acoustic_model.write_text("placeholder", encoding="utf-8")
    monkeypatch.setattr(
        "vocal_analyzer.engine.alignment.shutil.which",
        lambda command: f"/usr/bin/{command}",
    )
    captured: dict[str, list[str]] = {}

    def runner(command: list[str]) -> subprocess.CompletedProcess[str]:
        captured["command"] = command
        output_dir = Path(command[5])
        nested_dir = output_dir / "speaker_1"
        nested_dir.mkdir()
        nested_dir.joinpath("sample.TextGrid").write_text(
            """
File type = "ooTextFile"
Object class = "TextGrid"

item [1]:
    class = "IntervalTier"
    name = "words"
    intervals [1]:
        xmin = 0.12
        xmax = 0.34
        text = "sip"
""",
            encoding="utf-8",
        )
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    backend = MontrealForcedAlignerBackend(
        MontrealForcedAlignerConfig(
            dictionary_path=dictionary,
            acoustic_model_path=acoustic_model,
            extra_args=("--beam", "10"),
        ),
        runner=runner,
    )

    result = backend.align(
        AlignmentRequest(audio_path=audio, transcript=_transcript(), language="en")
    )

    assert result.backend_name == "mfa"
    assert result.language == "en"
    assert result.word_segments == (TranscriptSegment(text="sip", start=0.12, end=0.34),)
    assert captured["command"] == [
        "mfa",
        "align",
        captured["command"][2],
        str(dictionary),
        str(acoustic_model),
        captured["command"][5],
        "--clean",
        "--quiet",
        "--beam",
        "10",
    ]


def test_mfa_backend_uses_direct_textgrid_before_nested_matches(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    audio = tmp_path / "sample.wav"
    dictionary = tmp_path / "dictionary.dict"
    acoustic_model = tmp_path / "english.zip"
    audio.write_bytes(b"fake wav")
    dictionary.write_text("SIP S IH P\n", encoding="utf-8")
    acoustic_model.write_text("placeholder", encoding="utf-8")
    monkeypatch.setattr(
        "vocal_analyzer.engine.alignment.shutil.which",
        lambda command: f"/usr/bin/{command}",
    )

    def runner(command: list[str]) -> subprocess.CompletedProcess[str]:
        output_dir = Path(command[5])
        output_dir.joinpath("sample.TextGrid").write_text(
            """
File type = "ooTextFile"
Object class = "TextGrid"

item [1]:
    class = "IntervalTier"
    name = "words"
    intervals [1]:
        xmin = 0.2
        xmax = 0.3
        text = "direct"
""",
            encoding="utf-8",
        )
        nested_dir = output_dir / "speaker_1"
        nested_dir.mkdir()
        nested_dir.joinpath("sample.TextGrid").write_text(
            """
File type = "ooTextFile"
Object class = "TextGrid"

item [1]:
    class = "IntervalTier"
    name = "words"
    intervals [1]:
        xmin = 0.12
        xmax = 0.34
        text = "nested"
""",
            encoding="utf-8",
        )
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    backend = MontrealForcedAlignerBackend(
        MontrealForcedAlignerConfig(
            dictionary_path=dictionary,
            acoustic_model_path=acoustic_model,
        ),
        runner=runner,
    )

    result = backend.align(AlignmentRequest(audio_path=audio, transcript=_transcript()))

    assert result.word_segments == (
        TranscriptSegment(text="direct", start=0.2, end=0.3),
    )


def test_mfa_backend_textgrid_lookup_uses_literal_stem(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    audio = tmp_path / "sample[1].wav"
    dictionary = tmp_path / "dictionary.dict"
    acoustic_model = tmp_path / "english.zip"
    audio.write_bytes(b"fake wav")
    dictionary.write_text("SIP S IH P\n", encoding="utf-8")
    acoustic_model.write_text("placeholder", encoding="utf-8")
    monkeypatch.setattr(
        "vocal_analyzer.engine.alignment.shutil.which",
        lambda command: f"/usr/bin/{command}",
    )

    def runner(command: list[str]) -> subprocess.CompletedProcess[str]:
        output_dir = Path(command[5])
        nested_dir = output_dir / "speaker_1"
        nested_dir.mkdir()
        nested_dir.joinpath("sample[1].TextGrid").write_text(
            """
File type = "ooTextFile"
Object class = "TextGrid"

item [1]:
    class = "IntervalTier"
    name = "words"
    intervals [1]:
        xmin = 0.12
        xmax = 0.34
        text = "sip"
""",
            encoding="utf-8",
        )
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    backend = MontrealForcedAlignerBackend(
        MontrealForcedAlignerConfig(
            dictionary_path=dictionary,
            acoustic_model_path=acoustic_model,
        ),
        runner=runner,
    )

    result = backend.align(AlignmentRequest(audio_path=audio, transcript=_transcript()))

    assert result.word_segments == (TranscriptSegment(text="sip", start=0.12, end=0.34),)


def test_mfa_backend_rejects_ambiguous_textgrid_matches(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    audio = tmp_path / "sample.wav"
    dictionary = tmp_path / "dictionary.dict"
    acoustic_model = tmp_path / "english.zip"
    audio.write_bytes(b"fake wav")
    dictionary.write_text("SIP S IH P\n", encoding="utf-8")
    acoustic_model.write_text("placeholder", encoding="utf-8")
    monkeypatch.setattr(
        "vocal_analyzer.engine.alignment.shutil.which",
        lambda command: f"/usr/bin/{command}",
    )

    def runner(command: list[str]) -> subprocess.CompletedProcess[str]:
        output_dir = Path(command[5])
        for speaker in ("speaker_1", "speaker_2"):
            nested_dir = output_dir / speaker
            nested_dir.mkdir()
            nested_dir.joinpath("sample.TextGrid").write_text(
                """
File type = "ooTextFile"
Object class = "TextGrid"

item [1]:
    class = "IntervalTier"
    name = "words"
    intervals [1]:
        xmin = 0.12
        xmax = 0.34
        text = "sip"
""",
                encoding="utf-8",
            )
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    backend = MontrealForcedAlignerBackend(
        MontrealForcedAlignerConfig(
            dictionary_path=dictionary,
            acoustic_model_path=acoustic_model,
        ),
        runner=runner,
    )

    with pytest.raises(AlignmentBackendError, match="multiple TextGrids"):
        backend.align(AlignmentRequest(audio_path=audio, transcript=_transcript()))


def test_mfa_backend_wraps_corpus_preparation_errors(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    audio = tmp_path / "missing.wav"
    dictionary = tmp_path / "dictionary.dict"
    acoustic_model = tmp_path / "english.zip"
    dictionary.write_text("SIP S IH P\n", encoding="utf-8")
    acoustic_model.write_text("placeholder", encoding="utf-8")
    monkeypatch.setattr(
        "vocal_analyzer.engine.alignment.shutil.which",
        lambda command: f"/usr/bin/{command}",
    )
    backend = MontrealForcedAlignerBackend(
        MontrealForcedAlignerConfig(
            dictionary_path=dictionary,
            acoustic_model_path=acoustic_model,
        )
    )

    with pytest.raises(AlignmentBackendError, match="Failed to prepare"):
        backend.align(AlignmentRequest(audio_path=audio, transcript=_transcript()))


def test_mfa_backend_wraps_runner_file_not_found(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    audio = tmp_path / "sample.wav"
    dictionary = tmp_path / "dictionary.dict"
    acoustic_model = tmp_path / "english.zip"
    audio.write_bytes(b"fake wav")
    dictionary.write_text("SIP S IH P\n", encoding="utf-8")
    acoustic_model.write_text("placeholder", encoding="utf-8")
    monkeypatch.setattr(
        "vocal_analyzer.engine.alignment.shutil.which",
        lambda command: f"/usr/bin/{command}",
    )
    backend = MontrealForcedAlignerBackend(
        MontrealForcedAlignerConfig(
            dictionary_path=dictionary,
            acoustic_model_path=acoustic_model,
        ),
        runner=lambda command: (_ for _ in ()).throw(FileNotFoundError),
    )

    with pytest.raises(AlignmentUnavailableError, match="was not found"):
        backend.align(AlignmentRequest(audio_path=audio, transcript=_transcript()))


def test_mfa_backend_surfaces_cli_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    audio = tmp_path / "sample.wav"
    dictionary = tmp_path / "dictionary.dict"
    acoustic_model = tmp_path / "english.zip"
    audio.write_bytes(b"fake wav")
    dictionary.write_text("SIP S IH P\n", encoding="utf-8")
    acoustic_model.write_text("placeholder", encoding="utf-8")
    monkeypatch.setattr(
        "vocal_analyzer.engine.alignment.shutil.which",
        lambda command: f"/usr/bin/{command}",
    )
    backend = MontrealForcedAlignerBackend(
        MontrealForcedAlignerConfig(
            dictionary_path=dictionary,
            acoustic_model_path=acoustic_model,
        ),
        runner=lambda command: subprocess.CompletedProcess(
            command, 2, stdout="", stderr="bad corpus"
        ),
    )

    with pytest.raises(AlignmentBackendError, match="bad corpus"):
        backend.align(AlignmentRequest(audio_path=audio, transcript=_transcript()))
