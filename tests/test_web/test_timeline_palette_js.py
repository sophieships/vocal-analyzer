"""jsdom coverage for timeline-palette.ts' design-token colour resolution (#352).

The pure hex/parse helpers are node-tested in test_timeline_palette_helpers_js.py; the
getComputedStyle runtime path only runs in a real DOM, so it is exercised
here under jsdom (like test_studio_static.py's gender-pill harness). Two
behaviours the fallback-and-warn breadcrumb exists for are pinned:

  - resolveTokenRgba resolves a named / rgba() token through getComputedStyle
    (composing the token's own alpha) and REJECTS an invalid assignment via a
    sentinel — a real browser silently drops `style.color = <invalid>`, leaving
    the probe's inherited colour, so without the sentinel we'd paint the wrong
    (inherited) colour and never warn.
  - refreshPalette warns exactly ONCE for a present-but-unresolvable token
    (here a token that computes to fully transparent) and stays SILENT for an
    absent token — and the warn does not re-fire on a second refresh (the
    dedupe that keeps a Settings-driven refresh storm from spamming it).

Skips locally without node + jsdom; fails loudly under VOCAL_REQUIRE_GOLDEN=1.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC_DIR = Path("src/vocal_analyzer/web/static")
REPO_ROOT = Path(__file__).resolve().parents[2]
WEB_GOLDEN_NODE_MODULES = REPO_ROOT / "tests" / "web_golden" / "node_modules"


def _require_dom_runtime() -> None:
    """Require node + jsdom; skip locally, fail loudly under CI."""
    require_failure = os.environ.get("VOCAL_REQUIRE_GOLDEN") == "1"

    def _skip_or_fail(message: str) -> None:
        if require_failure:
            raise AssertionError(
                f"VOCAL_REQUIRE_GOLDEN=1 but {message}. CI must install node and "
                "run 'make web-golden-install' before pytest."
            )
        pytest.skip(message)

    if shutil.which("node") is None:
        _skip_or_fail("node is required for the timeline palette DOM test")
    if not (WEB_GOLDEN_NODE_MODULES / "jsdom").exists():
        _skip_or_fail(
            "tests/web_golden/node_modules/jsdom is missing — "
            "run 'make web-golden-install' to install jsdom"
        )


_HARNESS = r"""
const { JSDOM } = require('jsdom');
const { pathToFileURL } = require('url');
const [palettePath] = process.argv.slice(2);

(async () => {
const { bundleModule } = await import(
  pathToFileURL(process.cwd() + '/tests/web_golden/module-entry.mjs').href
);

const dom = new JSDOM(
  '<!doctype html><html><body></body></html>',
  { url: 'http://localhost/#recordings', runScripts: 'dangerously', pretendToBeVisual: true },
);
const { window } = dom;

// Capture the palette breadcrumb — refreshPalette warns through window.console.
const warns = [];
window.console.warn = (...a) => warns.push(a.map(String).join(' '));

const script = window.document.createElement('script');
script.textContent = (await bundleModule(palettePath, 'paletteModule')).toString();
window.document.body.appendChild(script);

const palette = window.paletteModule;
const resolve = palette.resolveTokenRgba;

const out = {};
// A named colour resolves through getComputedStyle to the requested alpha.
out.named = resolve('rebeccapurple', 0.4);            // -> rgb(102,51,153)
// A token that carries its own alpha composes with the requested alpha.
out.alphaCompose = resolve('rgba(255, 0, 0, 0.5)', 0.4); // 0.4 * 0.5 = 0.2
// A colour that resolves to fully transparent is unresolvable (a paint colour
// resolving to invisible is a bug, not a success).
out.transparentDirect = resolve('transparent', 0.4);
// An INVALID assignment is rejected by the browser (sentinel survives) -> null,
// NOT an arbitrary inherited colour.
out.invalidRejected = resolve('not-a-real-colour', 0.4);
// The hex fast path never touches the DOM.
out.hexFast = resolve('#3FD8A4', 0.4);

// refreshPalette warn split + dedupe: --band-lane is PRESENT but computes to
// transparent (unresolvable) so it warns; every other token is ABSENT (no
// stylesheet) so it stays silent. A second refresh must NOT re-warn.
window.document.documentElement.style.setProperty('--band-lane', 'transparent');
const bandFallback = palette.TL.band;
palette.refreshPalette();
palette.refreshPalette();
out.warns = warns.slice();
out.bandFallbackHeld = palette.TL.band === bandFallback;

console.log(JSON.stringify(out));
})().catch((e) => { process.stderr.write((e && e.stack) || String(e)); process.exit(1); });
"""


def test_resolve_token_rgba_runtime_path(tmp_path: Path) -> None:
    _require_dom_runtime()
    harness = tmp_path / "harness.cjs"
    harness.write_text(_HARNESS, encoding="utf-8")
    env = dict(os.environ)
    env["NODE_PATH"] = str(WEB_GOLDEN_NODE_MODULES)
    result = subprocess.run(
        ["node", str(harness), "web/app/studio/timeline-palette.ts"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        env=env,
        check=False,
    )
    assert result.returncode == 0, f"node harness failed:\n{result.stdout}\n{result.stderr}"
    out = json.loads(result.stdout.strip())

    # Named colour resolves through getComputedStyle at the requested alpha.
    assert out["named"] == "rgba(102,51,153,0.4)"
    # The token's own alpha composes with the requested one (0.4 * 0.5).
    assert out["alphaCompose"] == "rgba(255,0,0,0.2)"
    # Transparent and an invalid (browser-rejected) assignment are both null —
    # the sentinel is what makes the invalid case null instead of an inherited
    # colour that parseRgb would happily accept.
    assert out["transparentDirect"] is None
    assert out["invalidRejected"] is None
    # Hex fast path unchanged.
    assert out["hexFast"] == "rgba(63,216,164,0.4)"

    # The present-but-transparent token warns exactly once across two refreshes
    # (dedupe), naming the token and its value; the absent tokens stay silent.
    assert len(out["warns"]) == 1, f"expected one deduped warn, got {out['warns']}"
    assert "--band-lane" in out["warns"][0]
    assert "transparent" in out["warns"][0]
    # The unresolvable token kept the visible dark fallback (never painted invisible).
    assert out["bandFallbackHeld"] is True
