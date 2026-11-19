"""The jsdom runner behind the Settings DOM tests.

``settings-harness.cjs`` bundles ``web/app/settings.ts`` into a jsdom window with a stubbed
application and drives each named scenario. ``render_settings`` renders a set of scenarios in
one node process and returns what each one observed, keyed by name. The scenario inputs and
save statuses below are shared by test_settings_static.py and test_settings_profile_bands_dom.py.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
WEB_GOLDEN_NODE_MODULES = REPO_ROOT / "tests" / "web_golden" / "node_modules"
SETTINGS_JS = REPO_ROOT / "web/app/settings.ts"
SETTINGS_HARNESS = Path(__file__).with_name("settings-harness.cjs")

# Scenario inputs and expected values the Settings DOM test modules share.
TRANSCRIPTION_MLX_MISSING = {"transcription": {"faster_whisper": True, "mlx": False}}
LAST_HEADLINES = {"f0": 150.0, "formant_dispersion": 1250.0, "pitch_expressiveness": 4.2}
SAVED_STATUS = {"state": "saved", "text": "Saved", "inEffect": None}


def failed_status(in_effect: str) -> dict:
    """The save status of a control whose save failed, naming what is still in effect."""
    return {"state": "failed", "text": "Didn't save. · Retry", "inEffect": in_effect}


def _require_dom_runtime() -> None:
    """Require node + jsdom; skip locally, fail loudly under CI.

    Mirrors test_practice_recap_dom.py: locally the test skips cleanly when the
    contributor has not run ``make web-golden-install``; CI sets
    ``VOCAL_REQUIRE_GOLDEN=1`` so a missing runtime fails instead of silently
    passing.
    """
    require_failure = os.environ.get("VOCAL_REQUIRE_GOLDEN") == "1"

    def _skip_or_fail(message: str) -> None:
        if require_failure:
            raise AssertionError(
                f"VOCAL_REQUIRE_GOLDEN=1 but {message}. CI must install node and "
                "run 'make web-golden-install' before pytest."
            )
        pytest.skip(message)

    if shutil.which("node") is None:
        _skip_or_fail("node is required for the Settings capability DOM test")
    if not (WEB_GOLDEN_NODE_MODULES / "jsdom").exists():
        _skip_or_fail(
            "tests/web_golden/node_modules/jsdom is missing — "
            "run 'make web-golden-install' to install jsdom"
        )


def render_settings(scenarios: dict[str, dict]) -> dict[str, dict]:
    """Render every scenario in one node process, keyed by name."""
    _require_dom_runtime()
    env = dict(os.environ)
    env["NODE_PATH"] = str(WEB_GOLDEN_NODE_MODULES)
    env["SCENARIOS_JSON"] = json.dumps(scenarios)
    result = subprocess.run(
        ["node", str(SETTINGS_HARNESS), str(SETTINGS_JS)],
        capture_output=True,
        text=True,
        timeout=120,
        env=env,
        check=False,
    )
    assert result.returncode == 0, (
        f"settings DOM harness failed:\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )
    return json.loads(result.stdout)
