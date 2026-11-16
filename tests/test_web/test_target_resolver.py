"""What the browser answers without the analysis runtime matches what the runtime would return."""

from __future__ import annotations

import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

from vocal_analyzer.models.profiles import BUILTIN_PROFILES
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
    for profile in BUILTIN_PROFILES:
        for name, overrides in OVERRIDES.items():
            preferences = {"target_overrides": overrides}
            expected = present_targets(entry._profile(profile, preferences))
            cases.append({
                "name": f"{profile}: {name}",
                "config": {"goal_profile": profile},
                "preferences": preferences,
                "expected": expected,
            })
    with pytest.raises(ValueError):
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


def _exercises_request(reports, goal_profile="feminine_reference"):
    config = {"goal_profile": goal_profile}
    return json.dumps({"reports": reports, "config": config, "preferences": {}})


@pytest.mark.parametrize("goal_profile", sorted(BUILTIN_PROFILES))
def test_catalog_exercises_are_the_runtime_library_without_recordings(goal_profile):
    catalog = json.loads((REPO_ROOT / "web" / "app" / "application" / "catalog.json").read_text())
    entry = _browser_entry()
    runtime_library = json.loads(entry.exercises_json(_exercises_request([], goal_profile)))
    assert runtime_library == catalog["exercises"][goal_profile]


def test_exercises_from_analysis_sections_match_full_reports(
    tmp_path, sine_120hz, sine_170hz, sine_200hz
):
    entry = _browser_entry()
    reports = []
    for index, sound in enumerate((sine_120hz, sine_170hz, sine_200hz)):
        audio = tmp_path / f"take-{index}.wav"
        sound.scale_peak(0.5)
        sound.save(str(audio), "WAV")
        request = {
            "path": str(audio),
            "settings": {},
            "config": {
                "goal_profile": "feminine_reference",
                "whisper_model": "base",
                "whisper_backend": "auto",
            },
            "preferences": {},
        }
        response = json.loads(
            entry.analyze_json(json.dumps(request), lambda _: None, lambda: False)
        )
        reports.append(response["report"])
    full = json.loads(entry.exercises_json(_exercises_request(reports)))
    projected = [{"analysis": report["analysis"]} for report in reports]
    assert json.loads(entry.exercises_json(_exercises_request(projected))) == full
    assert full != json.loads(entry.exercises_json(_exercises_request([])))


@pytest.mark.parametrize("case", json.loads(
    (REPO_ROOT / "tests/fixtures/web/goal_fingerprint_cases.json").read_text()
), ids=lambda case: case["name"])
def test_effective_goal_fingerprint(case):
    from vocal_analyzer.models.profiles import effective_goal_fingerprint

    if "error" in case:
        with pytest.raises(ValueError, match=case["error"]):
            effective_goal_fingerprint(*case["args"])
    else:
        assert effective_goal_fingerprint(*case["args"]) == case["expected"]


def test_fingerprint_rejects_an_integer_too_large_for_a_double():
    from vocal_analyzer.models.profiles import effective_goal_fingerprint

    with pytest.raises(ValueError, match="finite"):
        effective_goal_fingerprint("feminine_reference", 10**400, 255, 1100, 1300, "up", "up", 1)


def test_canonical_definition_formats_numbers_like_javascript():
    from vocal_analyzer.models.profiles import canonical_definition, definition_digest

    payload = {"b": 1e21, "g": [True, None, "x"], "a": 0.25, "c": 8.0, "d": -0.0, "e": 1e-7,
               "f": 1000000000000000128, "😀": 1, "\ufffd": 2}
    assert canonical_definition(payload) == (
        '{"a":0.25,"b":1e+21,"c":8,"d":0,"e":1e-7,"f":1000000000000000100,'
        '"g":[true,null,"x"],"\ufffd":2,"😀":1}'
    )
    assert definition_digest({"time_s": 0.21}) != definition_digest({"time_s": 0.24})
    assert definition_digest({"time_s": 8}) == definition_digest({"time_s": 8.0})
    with pytest.raises(ValueError, match="finite"):
        definition_digest({"value": float("inf")})


@pytest.mark.requires_node
@pytest.mark.live_python
def test_definition_digest_matches_typescript_on_a_served_definition():
    from vocal_analyzer.exercises.models import ExerciseDefinition
    from vocal_analyzer.models.profiles import definition_digest

    payload = json.loads((REPO_ROOT / "tests/fixtures/web/digest_definition.json").read_text())
    served = ExerciseDefinition.from_dict(payload).to_dict()
    # The digest covers the served definition without its derived separation policy.
    assert served.pop("separation_policy") is None
    assert served == payload
    result = subprocess.run([
        "node_modules/.bin/tsx", "--eval",
        "import {definitionDigest} from './web/app/application/targets.ts';"
        "import definition from './tests/fixtures/web/digest_definition.json';"
        "definitionDigest(definition).then(console.log);",
    ], cwd=REPO_ROOT, capture_output=True, text=True, check=True)
    assert definition_digest(payload) == result.stdout.strip() == "022bc25f298329b5"
