"""Import-hygiene guard for the CLI entry point.

Importing ``vocal_analyzer.cli.app`` registers every command, so it must stay
free of the acoustics stack: constant-only imports used to drag parselmouth,
numpy, and the whole engine/perception graph into a bare ``--help`` (~99 ms of
the ~115 ms cold start). Leaf constant/type modules plus deferred command-body
imports fixed that; this test pins the win so a future module-scope import of
the heavy stack fails loudly here instead of silently regressing cold start.
"""

from __future__ import annotations

import subprocess
import sys


def test_importing_cli_app_does_not_pull_acoustics_stack() -> None:
    """A fresh ``import vocal_analyzer.cli.app`` loads neither parselmouth nor the analyzer.

    Run in a subprocess so the assertion sees a pristine ``sys.modules`` rather
    than whatever the in-process test session already imported.
    """
    code = (
        "import sys, vocal_analyzer.cli.app; "
        "assert 'parselmouth' not in sys.modules, "
        "'importing cli.app pulled parselmouth'; "
        "assert 'vocal_analyzer.engine.analyzer' not in sys.modules, "
        "'importing cli.app pulled engine.analyzer'"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, (
        "cli.app import hygiene regressed:\n"
        f"--- stdout ---\n{result.stdout}\n--- stderr ---\n{result.stderr}"
    )
