"""Node-driven unit tests for the descriptor layout reducers (descriptors.js).

The Customize edit mode (PR 9) is built from these pure array transforms, so
they are tested in isolation without a DOM: reorder / move / hide / addBlock /
setFields / swapField, plus immutability (every reducer returns a new array and
never mutates its input). Skips without node.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

DESCRIPTORS_JS = Path("src/vocal_analyzer/web/static/descriptors.js")

HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const [p] = process.argv.slice(2);
global.window = undefined;
vm.runInThisContext(fs.readFileSync(p, 'utf8'), { filename: p });
const D = globalThis.vaDescriptors;

function ids(blocks) { return blocks.map(function (b) { return b.id; }); }
const base = [
  { id: 'a', type: 'hero' },
  { id: 'b', type: 'standing_strip', fields: ['f0'] },
  { id: 'c', type: 'recordings' },
];

// indexOfId
assert.strictEqual(D.indexOfId(base, 'b'), 1);
assert.strictEqual(D.indexOfId(base, 'zz'), -1);

// reorder: move index 0 -> 2; out-of-range from is a no-op copy; to clamps
assert.deepStrictEqual(ids(D.reorder(base, 0, 2)), ['b', 'c', 'a'], 'reorder 0->2');
assert.deepStrictEqual(ids(D.reorder(base, 2, 0)), ['c', 'a', 'b'], 'reorder 2->0');
assert.deepStrictEqual(ids(D.reorder(base, 5, 0)), ['a', 'b', 'c'], 'out-of-range from copies');
assert.deepStrictEqual(ids(D.reorder(base, 0, 99)), ['b', 'c', 'a'], 'to clamps to end');

// move by id
assert.deepStrictEqual(ids(D.move(base, 'a', 2)), ['b', 'c', 'a'], 'move a to end');
assert.deepStrictEqual(ids(D.move(base, 'nope', 0)), ['a', 'b', 'c'], 'unknown id copies');

// hide
assert.deepStrictEqual(ids(D.hide(base, 'b')), ['a', 'c'], 'hide b');
assert.deepStrictEqual(ids(D.hide(base, 'zz')), ['a', 'b', 'c'], 'hide unknown is a copy');

// addBlock: append; dedupe on id
assert.deepStrictEqual(
  ids(D.addBlock(base, { id: 'd', type: 'metric_channel', fields: ['vtl_cm'] })),
  ['a', 'b', 'c', 'd'],
  'addBlock appends'
);
const dup = D.addBlock(base, { id: 'a', type: 'hero' });
assert.deepStrictEqual(ids(dup), ['a', 'b', 'c'], 'duplicate id is a no-op');

// setFields: replace the field list of one block
const sf = D.setFields(base, 'b', ['formant_dispersion', 'vtl_cm']);
assert.deepStrictEqual(sf[1].fields, ['formant_dispersion', 'vtl_cm'], 'setFields replaces');
assert.deepStrictEqual(base[1].fields, ['f0'], 'setFields does not mutate input');

// setFields on an unknown id is a no-op copy (stale id during a drag/re-render)
const sfMiss = D.setFields(base, 'zz', ['x']);
assert.deepStrictEqual(ids(sfMiss), ['a', 'b', 'c'], 'setFields unknown id copies');
assert.deepStrictEqual(sfMiss[1].fields, ['f0'], 'setFields unknown id unchanged');

// swapField: replace one field in place, preserving position
const swap = D.swapField([{ id: 'x', type: 't', fields: ['a', 'b', 'c'] }], 'x', 'b', 'z');
assert.deepStrictEqual(swap[0].fields, ['a', 'z', 'c'], 'swapField in place');
// swapping a field that isn't present is a no-op (still a fresh copy)
const noSwap = D.swapField([{ id: 'x', type: 't', fields: ['a'] }], 'x', 'b', 'z');
assert.deepStrictEqual(noSwap[0].fields, ['a'], 'swap of absent field is a no-op');
// swapField on an unknown id is a no-op copy
const swMiss = D.swapField(base, 'zz', 'f0', 'x');
assert.deepStrictEqual(ids(swMiss), ['a', 'b', 'c'], 'swap unknown id copies');

// Immutability: no reducer mutates its input array or block objects.
const snapshot = JSON.stringify(base);
D.reorder(base, 0, 2);
D.move(base, 'a', 2);
D.hide(base, 'b');
D.addBlock(base, { id: 'd', type: 'metric_channel' });
D.setFields(base, 'b', ['x']);
assert.strictEqual(JSON.stringify(base), snapshot, 'input is never mutated');

// reconcile: saved layout (registry-filtered, deduped) or fallback
D.registerBlock('hero', function () {});
D.registerBlock('strip', function () {});
const fallback = [{ id: 'h', type: 'hero' }, { id: 's', type: 'strip' }];
assert.deepStrictEqual(ids(D.reconcile(null, fallback)), ['h', 's'], 'null saved -> fallback');
assert.deepStrictEqual(ids(D.reconcile([], fallback)), ['h', 's'], 'empty saved -> fallback');
const savedLayout = [
  { id: 's', type: 'strip' },
  { id: 'x', type: 'unregistered' }, // dropped (no renderer)
  { id: 's', type: 'hero' },         // dropped (dup id)
  { id: 'h', type: 'hero' },
];
assert.deepStrictEqual(ids(D.reconcile(savedLayout, fallback)), ['s', 'h'], 'keeps known + unique');
assert.deepStrictEqual(
  ids(D.reconcile([{ id: 'z', type: 'nope' }], fallback)), ['h', 's'], 'all stale -> fallback'
);
const cloned = D.reconcile(null, fallback);
cloned[0].id = 'MUT';
assert.strictEqual(fallback[0].id, 'h', 'reconcile clones the fallback');
// reconcile clones the SAVED path too (mutating the result can't alias input)
const savedInput = [{ id: 's', type: 'strip', fields: ['a'] }];
const reSaved = D.reconcile(savedInput, fallback);
reSaved[0].fields.push('b');
assert.deepStrictEqual(savedInput[0].fields, ['a'], 'reconcile clones kept blocks');
// reconcile drops a malformed entry (missing id / not an object) -> fallback
const malformed = D.reconcile([{ type: 'strip' }, null], fallback);
assert.deepStrictEqual(ids(malformed), ['h', 's'], 'malformed -> fallback');

// nextUniqueId: lowest free "<prefix>-N" not present in the layout
assert.strictEqual(D.nextUniqueId([], 'mc'), 'mc-1', 'first id');
assert.strictEqual(D.nextUniqueId([{ id: 'mc-1', type: 't' }], 'mc'), 'mc-2', 'skips existing');
const twoMc = [{ id: 'mc-2', type: 't' }, { id: 'mc-1', type: 't' }];
assert.strictEqual(D.nextUniqueId(twoMc, 'mc'), 'mc-3', 'skips from the bottom');

// addableBlocks: repeatable always offered; non-repeatable only when absent; [] at cap
const offerable = [
  { type: 'metric_channel', repeatable: true },
  { type: 'hero', repeatable: false },
  { type: 'strip', repeatable: false },
];
const present = [{ id: 'h', type: 'hero' }];
const offered = D.addableBlocks(present, offerable, 10).map(function (o) { return o.type; });
assert.deepStrictEqual(offered, ['metric_channel', 'strip'], 'offers repeatable + absent');
assert.deepStrictEqual(D.addableBlocks([{ id: 'a', type: 't' }], offerable, 1), [], 'empty at cap');

console.log('OK');
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is required for frontend JS tests")
def test_descriptor_reducers(tmp_path: Path) -> None:
    harness = tmp_path / "harness.cjs"
    harness.write_text(HARNESS, encoding="utf-8")
    result = subprocess.run(
        ["node", str(harness), str(DESCRIPTORS_JS)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"node harness failed:\n{result.stdout}\n{result.stderr}"
    assert "OK" in result.stdout
