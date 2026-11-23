"""Backend resolution tests for the public transcription facade."""

from unittest.mock import patch

import pytest

from vocal_analyzer.engine.transcription import resolve_whisper_backend
from vocal_analyzer.engine.transcription_errors import WhisperNotAvailableError


def test_resolve_auto_prefers_mlx_on_macos_arm64_when_installed():
    with (
        patch("vocal_analyzer.engine.transcription._is_macos_arm64", return_value=True),
        patch(
            "vocal_analyzer.engine.transcription.module_installed",
            return_value=True,
        ),
    ):
        assert resolve_whisper_backend("auto") == "mlx"


def test_resolve_auto_falls_back_to_faster_whisper_when_mlx_missing():
    with (
        patch("vocal_analyzer.engine.transcription._is_macos_arm64", return_value=True),
        patch(
            "vocal_analyzer.engine.transcription.module_installed",
            return_value=False,
        ),
    ):
        assert resolve_whisper_backend("auto") == "faster-whisper"


def test_resolve_auto_falls_back_to_faster_whisper_off_apple_silicon():
    with (
        patch("vocal_analyzer.engine.transcription._is_macos_arm64", return_value=False),
        patch(
            "vocal_analyzer.engine.transcription.module_installed",
            return_value=True,
        ),
    ):
        assert resolve_whisper_backend("auto") == "faster-whisper"


def test_resolve_explicit_mlx_rejects_non_apple_silicon():
    with (
        patch(
            "vocal_analyzer.engine.transcription._is_macos_arm64",
            return_value=False,
        ),
        pytest.raises(WhisperNotAvailableError, match="macOS arm64"),
    ):
        resolve_whisper_backend("mlx")


def test_resolve_explicit_mlx_rejects_missing_dependency():
    with (
        patch("vocal_analyzer.engine.transcription._is_macos_arm64", return_value=True),
        patch(
            "vocal_analyzer.engine.transcription.module_installed",
            return_value=False,
        ),
        pytest.raises(WhisperNotAvailableError, match="mlx-whisper is not installed"),
    ):
        resolve_whisper_backend("mlx")


def test_resolve_rejects_unknown_backend():
    with pytest.raises(ValueError, match="Unsupported Whisper backend"):
        resolve_whisper_backend("banana")


@pytest.mark.parametrize(
    ("system", "machine", "backend"),
    [
        ("Darwin", "arm64", "mlx"),
        ("Darwin", "x86_64", "faster-whisper"),
        ("Linux", "arm64", "faster-whisper"),
    ],
)
def test_auto_picks_mlx_only_on_an_apple_silicon_mac(system, machine, backend):
    with (
        patch("platform.system", return_value=system),
        patch("platform.machine", return_value=machine),
        patch("vocal_analyzer.engine.transcription.module_installed", return_value=True),
    ):
        assert resolve_whisper_backend("auto") == backend
