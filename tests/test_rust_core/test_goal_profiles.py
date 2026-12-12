"""Replay the Python profile rules captured before the port through both real bindings."""

import json
import math
import os
import subprocess
from pathlib import Path

import pytest
from vocal_analyzer_core import goal_profile_json

from tests.test_rust_core.replay import REPO

REFERENCE = json.loads(Path(__file__).with_name("goal_profiles.json").read_text())
WASM = os.environ.get("VOCAL_CORE_WASM", REPO / "web/vocal-core/vocal_core_wasm.wasm")
RUNNER = """
import { readFileSync } from 'node:fs';
import { loadVocalCore } from './web/vocal-core/vocal-core.ts';
const core = await loadVocalCore(new WebAssembly.Module(readFileSync(process.argv[1])));
const requests = JSON.parse(readFileSync(0, 'utf8'));
console.log(JSON.stringify(requests.map(request => {
  try { return core.goalProfileJson(request); }
  catch (error) { return error.message; }
})));
"""


@pytest.mark.requires_node
def test_profile_rules_against_python_and_wasm():
    requests = []
    native = []

    def check(action, expected, **fields):
        request = json.dumps({"action": action, **fields})
        result = goal_profile_json(request)
        assert result == json.dumps(expected), request
        requests.append(request)
        native.append(result)

    check("catalog", REFERENCE["catalog"])
    generated = REPO / "src/vocal_analyzer/models/goal_profiles.json"
    assert generated.read_text() == native[0] + "\n"
    for profile in REFERENCE["catalog"]:
        check("validate", profile["key"], key=profile["key"])
        check("resolve", profile, key=profile["key"])
    for fields, expected in REFERENCE["resolve"]:
        check("resolve", expected, **fields)
    catalog = {p["key"]: p for p in json.loads(native[0])}
    for key, metric, value, expected in REFERENCE["states"]:
        band = catalog[key]["target_bands"].get(metric)
        check("state", expected, band=band, value=math.nan if value == "NaN" else value)
    for action in ("validate", "resolve"):
        request = json.dumps({"action": action, "key": "unknown"})
        with pytest.raises(ValueError, match="Unknown voice goal profile") as exc:
            goal_profile_json(request)
        assert str(exc.value) == REFERENCE["invalid"]
        requests.append(request)
        native.append(str(exc.value))

    result = subprocess.run(
        ["node", "--input-type=module", "-e", RUNNER, WASM],
        input=json.dumps(requests),
        cwd=REPO,
        capture_output=True,
        text=True,
        check=True,
    )
    # Compare the original round-trip float strings, including the sign of zero.
    assert json.loads(result.stdout) == native
