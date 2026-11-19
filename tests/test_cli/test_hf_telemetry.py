"""The CLI, and the server ``vocal-analyzer serve`` starts, turn Hugging Face telemetry off."""

from __future__ import annotations

import os
import subprocess
import sys

import pytest

# Without huggingface_hub installed there is no telemetry to turn off.
pytest.importorskip("huggingface_hub")


def _telemetry_disabled(env: dict[str, str]) -> str:
    code = (
        "import vocal_analyzer.cli.app, huggingface_hub.constants as c; "
        "print(c.HF_HUB_DISABLE_TELEMETRY)"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True, env=env
    )
    return result.stdout.strip()


def test_importing_the_cli_disables_hugging_face_telemetry() -> None:
    env = {k: v for k, v in os.environ.items() if k != "HF_HUB_DISABLE_TELEMETRY"}

    assert _telemetry_disabled(env) == "True"


def test_a_telemetry_setting_the_user_chose_is_kept() -> None:
    env = {**os.environ, "HF_HUB_DISABLE_TELEMETRY": "0"}

    assert _telemetry_disabled(env) == "False"
