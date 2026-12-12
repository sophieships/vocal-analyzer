"""Replay complete libraries captured from Python before replacing its list builder."""

import json
import lzma
import os
import subprocess

import pytest
from vocal_analyzer_core import exercise_library_json

from tests.test_rust_core.replay import REPO

WASM = os.environ.get("VOCAL_CORE_WASM", REPO / "web/vocal-core/vocal_core_wasm.wasm")
RUNNER = """
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { loadVocalCore } from './web/vocal-core/vocal-core.ts';
const module = new WebAssembly.Module(readFileSync(process.argv[1]));
const core = await loadVocalCore(module);
const initial = core.liveAllocations();
const requests = JSON.parse(readFileSync(0, 'utf8'));
console.log(JSON.stringify(requests.map(request => {
  try { return core.exerciseLibraryJson(request); }
  catch (error) { return error.message; }
  finally { assert.deepEqual(core.liveAllocations(), initial); }
})));
const { exports: abi } = await WebAssembly.instantiate(module, { vocal_core: { now_ms: () => 0 } });
assert.equal(abi.profile_input(0xffffffff), 0);
assert.ok(abi.last_error_len() > 0);
abi.profile_free();
assert.equal(abi.live_allocation_count(), 0);
assert.equal(abi.live_allocation_bytes(), 0);
"""


@pytest.mark.requires_node
def test_exercise_library_against_python_and_wasm():
    with lzma.open(REPO / "tests/fixtures/rust_core/exercise_library.json.xz", "rt") as fixture:
        cases = json.load(fixture)
    requests, native = [], []
    for fields, expected in cases:
        request = json.dumps(fields)
        result = exercise_library_json(request)
        assert result == json.dumps(expected), fields
        requests.append(request)
        native.append(result)

    for invalid in (
        {"key": "unknown", "pitches": []},
        {"key": "feminine_reference", "pitches": [{}]},
    ):
        request = json.dumps(invalid)
        with pytest.raises(
            ValueError, match=r"Unknown voice goal profile|median must be numeric"
        ) as exc:
            exercise_library_json(request)
        requests.append(request)
        native.append(str(exc.value))

    wasm = subprocess.run(
        ["node", "--input-type=module", "-e", RUNNER, WASM],
        input=json.dumps(requests),
        cwd=REPO,
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(wasm.stdout) == native
