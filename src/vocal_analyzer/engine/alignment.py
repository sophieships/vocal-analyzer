"""Optional alignment backends for transcript-timed speech intervals.

The first alignment source is the status quo: Whisper/faster-whisper word
timestamps already exposed as :class:`TranscriptSegment` values. The MFA
backend is deliberately experimental and dependency-light: it shells out to a
caller-installed ``mfa`` command and caller-supplied dictionary/acoustic model
paths instead of adding forced-alignment packages to the base environment.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory
from types import MappingProxyType
from typing import ClassVar, Literal, Protocol, assert_never

from vocal_analyzer.models.transcription import TranscriptResult, TranscriptSegment

__all__ = [
    "AlignmentBackend",
    "AlignmentBackendError",
    "AlignmentBackendName",
    "AlignmentRequest",
    "AlignmentResult",
    "AlignmentUnavailableError",
    "MontrealForcedAlignerBackend",
    "MontrealForcedAlignerConfig",
    "TranscriptSegmentAlignmentBackend",
    "align_transcript",
    "get_alignment_backend",
    "parse_mfa_textgrid_words",
]

AlignmentBackendName = Literal["transcript", "mfa"]
Runner = Callable[[Sequence[str]], subprocess.CompletedProcess[str]]

_DEFAULT_MFA_COMMAND = "mfa"
_MFA_AUDIO_SUFFIXES = frozenset({".flac", ".wav"})
_TEXTGRID_SILENCE_LABELS = frozenset({"", "<eps>", "sil", "sp", "silence"})
_TIER_RE = re.compile(
    r"item\s*\[\d+\]\s*:(.*?)(?=\n\s*item\s*\[\d+\]\s*:|\Z)",
    re.DOTALL,
)
_TIER_NAME_RE = re.compile(r'name\s*=\s*"((?:[^"]|"")*)"')
_INTERVAL_RE = re.compile(
    r"intervals\s*\[\d+\]\s*:\s*"
    r"xmin\s*=\s*([-+]?(?:\d+(?:\.\d*)?|\.\d+))\s*"
    r"xmax\s*=\s*([-+]?(?:\d+(?:\.\d*)?|\.\d+))\s*"
    r'text\s*=\s*"((?:[^"]|"")*)"',
    re.DOTALL,
)


class AlignmentUnavailableError(RuntimeError):
    """Raised when a requested optional alignment backend is not configured."""


class AlignmentBackendError(RuntimeError):
    """Raised when an available alignment backend fails while running."""


@dataclass(frozen=True)
class AlignmentRequest:
    """Inputs needed by an alignment backend."""

    audio_path: Path
    transcript: TranscriptResult
    language: str | None = None


@dataclass(frozen=True)
class AlignmentResult:
    """Word-level alignment output shared by current and future backends."""

    backend_name: AlignmentBackendName
    word_segments: tuple[TranscriptSegment, ...]
    language: str | None = None
    metadata: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "metadata", MappingProxyType(dict(self.metadata)))


class AlignmentBackend(Protocol):
    """Protocol implemented by alignment sources."""

    name: AlignmentBackendName

    def is_available(self) -> bool:
        """Return whether the backend executable/dependency is installed."""

    def align(self, request: AlignmentRequest) -> AlignmentResult:
        """Align a transcript/audio pair into word intervals."""


class TranscriptSegmentAlignmentBackend:
    """Use existing transcript word timestamps as the alignment source."""

    name: ClassVar[AlignmentBackendName] = "transcript"

    def is_available(self) -> bool:
        return True

    def align(self, request: AlignmentRequest) -> AlignmentResult:
        if request.transcript is None:
            raise AlignmentUnavailableError(
                "Transcript alignment requires an existing TranscriptResult."
            )
        return AlignmentResult(
            backend_name=self.name,
            word_segments=tuple(request.transcript.segments),
            language=request.language,
            metadata={
                "source": "transcript_segments",
                "transcript_model": request.transcript.model_name,
            },
        )


@dataclass(frozen=True)
class MontrealForcedAlignerConfig:
    """Configuration for the experimental Montreal Forced Aligner backend."""

    dictionary_path: Path
    acoustic_model_path: Path
    command: str = _DEFAULT_MFA_COMMAND
    extra_args: tuple[str, ...] = ()


class MontrealForcedAlignerBackend:
    """Experimental adapter around the external ``mfa align`` command."""

    name: ClassVar[AlignmentBackendName] = "mfa"

    def __init__(
        self,
        config: MontrealForcedAlignerConfig,
        *,
        runner: Runner | None = None,
    ) -> None:
        self.config = config
        self._runner = runner or _run_mfa_command

    def is_available(self) -> bool:
        return shutil.which(self.config.command) is not None

    def align(self, request: AlignmentRequest) -> AlignmentResult:
        if request.transcript is None:
            raise AlignmentUnavailableError(
                "MFA alignment requires a transcript to write the corpus .lab file."
            )
        self._check_available()
        if request.audio_path.suffix.lower() not in _MFA_AUDIO_SUFFIXES:
            raise AlignmentUnavailableError(
                "MFA alignment requires WAV or FLAC audio; got "
                f"{request.audio_path.suffix or 'no extension'}."
            )

        with TemporaryDirectory(prefix="vocal-analyzer-mfa-") as tmp:
            root = Path(tmp)
            corpus_dir = root / "corpus"
            output_dir = root / "aligned"
            corpus_dir.mkdir()
            output_dir.mkdir()

            corpus_audio = corpus_dir / request.audio_path.name
            lab_text = _transcript_text_for_mfa(request.transcript)
            try:
                shutil.copy2(request.audio_path, corpus_audio)
                (corpus_dir / f"{request.audio_path.stem}.lab").write_text(
                    lab_text,
                    encoding="utf-8",
                )
            except OSError as exc:
                raise AlignmentBackendError(
                    f"Failed to prepare MFA corpus for {request.audio_path}."
                ) from exc

            command = [
                self.config.command,
                "align",
                str(corpus_dir),
                str(self.config.dictionary_path),
                str(self.config.acoustic_model_path),
                str(output_dir),
                "--clean",
                "--quiet",
                *self.config.extra_args,
            ]
            try:
                completed = self._runner(command)
            except FileNotFoundError as exc:
                raise AlignmentUnavailableError(
                    f"MFA command {self.config.command!r} was not found."
                ) from exc
            if completed.returncode != 0:
                message = completed.stderr.strip() or completed.stdout.strip()
                raise AlignmentBackendError(
                    f"MFA alignment failed with exit code {completed.returncode}: "
                    f"{message or 'no output'}"
                )

            textgrid = _find_textgrid(output_dir, request.audio_path.stem)
            words = parse_mfa_textgrid_words(textgrid)

        return AlignmentResult(
            backend_name=self.name,
            word_segments=tuple(words),
            language=request.language,
            metadata={
                "source": "montreal_forced_aligner",
                "dictionary": str(self.config.dictionary_path),
                "acoustic_model": str(self.config.acoustic_model_path),
            },
        )

    def _check_available(self) -> None:
        if shutil.which(self.config.command) is None:
            raise AlignmentUnavailableError(
                f"MFA command {self.config.command!r} is not installed. Install "
                "Montreal Forced Aligner separately and pass its command path."
            )
        missing = [
            str(path)
            for path in (self.config.dictionary_path, self.config.acoustic_model_path)
            if not path.exists()
        ]
        if missing:
            raise AlignmentUnavailableError(
                "MFA alignment requires existing dictionary and acoustic model paths; "
                f"missing: {', '.join(missing)}"
            )


def align_transcript(
    audio_path: Path,
    transcript: TranscriptResult,
    *,
    backend: AlignmentBackendName = "transcript",
    language: str | None = None,
    mfa_config: MontrealForcedAlignerConfig | None = None,
) -> AlignmentResult:
    """Align ``transcript`` to ``audio_path`` with a selected backend."""
    request = AlignmentRequest(
        audio_path=audio_path,
        transcript=transcript,
        language=language,
    )
    return get_alignment_backend(backend, mfa_config=mfa_config).align(request)


def get_alignment_backend(
    backend: AlignmentBackendName,
    *,
    mfa_config: MontrealForcedAlignerConfig | None = None,
) -> AlignmentBackend:
    """Return a configured alignment backend by name."""
    if backend == "transcript":
        return TranscriptSegmentAlignmentBackend()
    if backend == "mfa":
        if mfa_config is None:
            raise AlignmentUnavailableError(
                "MFA alignment requires MontrealForcedAlignerConfig."
            )
        return MontrealForcedAlignerBackend(mfa_config)
    assert_never(backend)


def parse_mfa_textgrid_words(
    textgrid_path: Path,
    *,
    tier_names: tuple[str, ...] = ("words", "word"),
) -> list[TranscriptSegment]:
    """Parse word intervals from an MFA TextGrid without a TextGrid dependency."""
    try:
        text = textgrid_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise AlignmentBackendError(
            f"Failed to read MFA TextGrid {textgrid_path}."
        ) from exc
    tier_names_normalized = {name.lower() for name in tier_names}
    for tier_match in _TIER_RE.finditer(text):
        tier = tier_match.group(1)
        name_match = _TIER_NAME_RE.search(tier)
        if name_match is None:
            continue
        tier_name = _unescape_textgrid_label(name_match.group(1)).lower()
        if tier_name not in tier_names_normalized:
            continue
        words = _parse_interval_tier_words(tier)
        if not words:
            raise AlignmentBackendError(
                f"Word tier {tier_name!r} in {textgrid_path} did not contain "
                "any non-silence word intervals."
            )
        return words
    raise AlignmentBackendError(
        f"No word tier named one of {', '.join(repr(name) for name in tier_names)} "
        f"found in {textgrid_path}."
    )


def _parse_interval_tier_words(tier: str) -> list[TranscriptSegment]:
    words: list[TranscriptSegment] = []
    for match in _INTERVAL_RE.finditer(tier):
        start = float(match.group(1))
        end = float(match.group(2))
        label = _unescape_textgrid_label(match.group(3)).strip()
        if label.lower() in _TEXTGRID_SILENCE_LABELS or end <= start:
            continue
        words.append(
            TranscriptSegment(
                text=label,
                start=round(start, 3),
                end=round(end, 3),
            )
        )
    return words


def _transcript_text_for_mfa(transcript: TranscriptResult) -> str:
    text = transcript.full_text.strip()
    if text:
        return text
    text = " ".join(segment.text for segment in transcript.segments).strip()
    if not text:
        raise AlignmentUnavailableError(
            "MFA alignment requires non-empty transcript text."
        )
    return text


def _find_textgrid(output_dir: Path, stem: str) -> Path:
    preferred = output_dir / f"{stem}.TextGrid"
    if preferred.exists():
        return preferred
    expected_name = f"{stem}.TextGrid"
    matches = sorted(
        path for path in output_dir.rglob("*.TextGrid") if path.name == expected_name
    )
    if not matches:
        raise AlignmentBackendError(
            f"MFA did not produce a TextGrid for {stem!r} in {output_dir}."
        )
    if len(matches) > 1:
        paths = ", ".join(str(path) for path in matches)
        raise AlignmentBackendError(
            f"MFA produced multiple TextGrids for {stem!r}: {paths}"
        )
    return matches[0]


def _unescape_textgrid_label(label: str) -> str:
    return label.replace('""', '"')


def _run_mfa_command(command: Sequence[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        list(command),
        check=False,
        capture_output=True,
        text=True,
    )
