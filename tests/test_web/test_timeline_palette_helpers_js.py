"""Node-driven unit tests for timeline-palette.ts' pure colour helpers.

hexToRgba, parseRgb and resolveTokenRgba's hex path, and refreshPalette's
fallback for a token the theme does not resolve. The getComputedStyle path
needs a DOM and is test_timeline_palette_js.py. Skips without node.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

WORKER_URL_HOOKS = Path(__file__).parents[1] / "web_golden" / "worker-url.mjs"

HARNESS = r"""
const assert = require('assert');

global.window = {
  location: { origin: "http://localhost" },
  devicePixelRatio: 1, addEventListener: function () {},
};
const palette = require(process.cwd() + "/web/app/studio/timeline-palette.ts");

// hexToRgba: hex tokens (short + long) convert; anything else returns null so
// refreshPalette keeps the fallback instead of feeding canvas a bad colour.
const hexToRgba = palette.hexToRgba;
assert.strictEqual(hexToRgba('#3FD8A4', 0.4), 'rgba(63,216,164,0.4)');
assert.strictEqual(hexToRgba(' #fff ', 1), 'rgba(255,255,255,1)');
assert.strictEqual(hexToRgba('color-mix(in srgb, red, blue)', 1), null);
assert.strictEqual(hexToRgba('', 1), null);
assert.strictEqual(hexToRgba(null, 1), null);

// parseRgb: getComputedStyle normalizes any colour to rgb()/rgba(); this parses
// that back to components (comma or space/slash form). Non-rgb strings -> null.
const parseRgb = palette.parseRgb;
assert.deepStrictEqual(parseRgb('rgb(63, 216, 164)'), { r: 63, g: 216, b: 164, a: 1 });
assert.deepStrictEqual(parseRgb('rgba(10, 20, 30, 0.5)'), { r: 10, g: 20, b: 30, a: 0.5 });
assert.deepStrictEqual(
  parseRgb('rgb(63 216 164 / 0.4)'), { r: 63, g: 216, b: 164, a: 0.4 }, 'space/slash form'
);
assert.strictEqual(parseRgb('#3fd8a4'), null, 'hex is not an rgb() string');
assert.strictEqual(parseRgb('oklch(0.7 0.1 200)'), null, 'unnormalized -> null');
assert.strictEqual(parseRgb(''), null);

// resolveTokenRgba: hex fast path composes the alpha; empty is null; a non-hex
// token with no DOM to normalize against is null (the getComputedStyle wiring
// only runs in a browser — here document is still undefined).
const resolveTokenRgba = palette.resolveTokenRgba;
assert.strictEqual(resolveTokenRgba('#3FD8A4', 0.4), 'rgba(63,216,164,0.4)', 'hex fast path');
assert.strictEqual(resolveTokenRgba('', 0.4), null, 'empty -> null');
assert.strictEqual(resolveTokenRgba('oklch(0.7 0.1 200)', 0.4), null, 'no DOM -> null');

// refreshPalette: resolves solid entries from the live tokens; a derived
// translucent entry whose token is unreadable keeps its dark fallback.
const TL = palette.TL;
const fallbackBand = TL.band;
global.document = { documentElement: {} };
global.window.getComputedStyle = () => ({
  getPropertyValue: (name) => ({ '--surface-0': '#f2f1f6', '--text-3': '#66636f' }[name] || ''),
});
palette.refreshPalette();
assert.strictEqual(TL.bg, '#f2f1f6', 'solid token resolved from the theme');
assert.strictEqual(TL.wave, 'rgba(102,99,111,0.5)', 'derived token resolved with alpha');
assert.strictEqual(TL.band, fallbackBand, 'missing token keeps the fallback');

console.log('OK');
"""


@pytest.mark.requires_node
def test_timeline_palette_helpers(tmp_path: Path) -> None:
    harness = tmp_path / "harness.cjs"
    harness.write_text(HARNESS, encoding="utf-8")
    result = subprocess.run(
        ["node", "--import", "tsx", "--import", str(WORKER_URL_HOOKS), str(harness)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"node harness failed:\n{result.stdout}\n{result.stderr}"
    assert "OK" in result.stdout
