"""Replay the Python exercise profiles captured before the port through both bindings."""

import json
import os
import subprocess
from pathlib import Path

import pytest
from vocal_analyzer_core import exercise_target_profile_json

from tests.test_rust_core.replay import REPO

WASM = os.environ.get("VOCAL_CORE_WASM", REPO / "web/vocal-core/vocal_core_wasm.wasm")
RUNNER = """
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { loadVocalCore } from './web/vocal-core/vocal-core.ts';
const core = await loadVocalCore(new WebAssembly.Module(readFileSync(process.argv[1])));
const requests = JSON.parse(readFileSync(0, 'utf8'));
const initial = core.liveAllocations();
console.log(JSON.stringify(requests.map(request => {
  try { return core.exerciseTargetProfileJson(request); }
  catch (error) { return error.message; }
  finally { assert.deepEqual(core.liveAllocations(), initial); }
})));
"""


def _restore_nonfinite(fields):
    for key, value in fields.items():
        if value in ("NaN", "Infinity", "-Infinity"):
            fields[key] = float(value)
    return fields


@pytest.mark.requires_node
def test_exercise_targets_against_python_and_wasm():
    reference = json.loads(
        Path(__file__).with_name("exercise_targets.json").read_text(),
        object_hook=_restore_nonfinite,
    )
    requests = []
    native = []
    for name, (fields, expected) in reference.items():
        request = json.dumps(fields)
        result = exercise_target_profile_json(request)
        assert result == json.dumps(expected), name
        requests.append(request)
        native.append(result)

    invalid = json.dumps({"pitches": [{"median": "unknown"}]})
    with pytest.raises(ValueError, match=r"^median must be numeric$") as exc:
        exercise_target_profile_json(invalid)
    requests.append(invalid)
    native.append(str(exc.value))

    assert _wasm(requests) == native


def _wasm(requests):
    result = subprocess.run(
        ["node", "--input-type=module", "-e", RUNNER, WASM],
        input=json.dumps(requests),
        cwd=REPO,
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(result.stdout)
