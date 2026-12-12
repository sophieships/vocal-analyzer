"""What the browser answers without the analysis runtime matches what the runtime would return."""

from __future__ import annotations

import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

from vocal_analyzer.models.profiles import builtin_goal_profiles
from vocal_analyzer.summaries.presentation import present_targets

REPO_ROOT = Path(__file__).resolve().parents[2]

OVERRIDES = {
    "none": {},
    "both bounds": {"pitch": {"low": 170.5, "high": 240}},
    "low only": {"resonance": {"low": 1200}},
    "high only": {"pitch": {"high": 200.25}},
    "explicit nulls": {"pitch": {"low": None, "high": 230}},
    "anchor only": {"pitch": {"anchor": 190}},
    "every metric": {
        "pitch": {"low": 150, "high": 180},
        "resonance": {"low": 1000, "high": 1400},
        "expressiveness": {"low": 2.5, "high": 7},
    },
    "low above the profile high": {"pitch": {"low": 300}},
    "high below the profile low": {"expressiveness": {"high": 2}},
    "low equals high": {"resonance": {"low": 1250, "high": 1250}},
    "low above high": {"pitch": {"low": 220, "high": 180}, "resonance": {"low": 1180}},
    "metric the profile does not target": {"spectral_tilt": {"low": -12, "high": -6}},
}


def _browser_entry():
    spec = importlib.util.spec_from_file_location(
        "browser_entry", REPO_ROOT / "web" / "browser-runtime" / "browser_entry.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.requires_node
@pytest.mark.live_python
def test_browser_target_resolver_matches_python(tmp_path, monkeypatch):
    entry = _browser_entry()
    cases = []
    for profile in builtin_goal_profiles():
        for name, overrides in OVERRIDES.items():
            preferences = {"target_overrides": overrides}
            expected = present_targets(entry._profile(profile, preferences))
            cases.append(
                {
                    "name": f"{profile}: {name}",
                    "config": {"goal_profile": profile},
                    "preferences": preferences,
                    "expected": expected,
                }
            )
    with pytest.raises(ValueError, match="unknown_profile"):
        entry._profile("unknown_profile", {})
    fixture = tmp_path / "target-cases.json"
    fixture.write_text(json.dumps(cases, allow_nan=False))
    monkeypatch.setenv("VA_TARGET_CASES", str(fixture))
    completed = subprocess.run(
        [
            "node_modules/.bin/tsx",
            "--test",
            "--test-reporter=tap",
            "tests/test_web/target-resolver.test.ts",
        ],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert f"# pass {len(cases) + 1}" in completed.stdout, completed.stdout


def test_the_digest_fixture_is_a_definition_the_server_serves():
    # goal-fingerprint.test.ts digests this fixture as the definition the server serves.
    from vocal_analyzer.exercises.models import ExerciseDefinition

    payload = json.loads((REPO_ROOT / "tests/fixtures/web/digest_definition.json").read_text())
    served = ExerciseDefinition.from_dict(payload).to_dict()
    assert served.pop("separation_policy") is None
    assert served.pop("guardrail") is None
    assert served == payload
