"""Static wiring coverage for the Studio detail pane (studio.js).

studio.js is DOM-heavy, so (per project convention) the contract-critical
wiring is pinned as source assertions; the pure helpers live in
studio-logic.js and are node-tested in test_studio_logic_js.py.

The gender-coding pill's click is the one interaction driven through a real
DOM (jsdom, like test_settings_static.py's capability harness): studio's old
local el() silently ignored the ``on`` option, so the pill was inert on click
— the shared vaDom.el made the handler live, and only a real dispatched click
can prove it stays that way.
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


def test_perception_spectrum_honors_the_gender_coding_toggle() -> None:
    """Settings promises gender coding off means "raw values and your own
    target band only" — and the masculine/androgynous/feminine spectrum IS
    that overlay. The rows must be gated on codingOn (they used to render
    from `ranges` unconditionally, so the toggle never touched them), with
    the footnote saying where the target band still shows."""
    source = (STATIC_DIR / "studio.js").read_text()

    assert "if (codingOn && hasBands(ranges.pitch))" in source
    assert "if (codingOn && hasBands(ranges.formant_dispersion))" in source
    assert "Reference bands hidden" in source
    assert "var spectrumFootnote = codingOn" in source


def test_reveal_animation_settles_after_render() -> None:
    """The .reveal entrance must not be able to freeze a block translucent
    (the verdict repeatedly screenshotted stuck at partial opacity after
    re-render/navigation). Every rendered .reveal block drops the class on
    animationend, with a timeout fallback for the paths where the animation
    is interrupted and the event never fires."""
    source = (STATIC_DIR / "studio.js").read_text()

    assert "function settleReveals(root)" in source
    assert 'node.addEventListener("animationend", settle, { once: true })' in source
    assert "setTimeout(settle, 900)" in source
    assert source.count("settleReveals(document.getElementById(") == 3


def _require_dom_runtime() -> None:
    """Require node + jsdom; skip locally, fail loudly under CI.

    Mirrors test_settings_static.py: locally the test skips cleanly when the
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
        _skip_or_fail("node is required for the Studio gender-pill DOM test")
    if not (WEB_GOLDEN_NODE_MODULES / "jsdom").exists():
        _skip_or_fail(
            "tests/web_golden/node_modules/jsdom is missing — "
            "run 'make web-golden-install' to install jsdom"
        )


# Boots studio.js under jsdom with a recording vaGenderPrefs stub, renders a
# take, clicks the gender-coding pill, and reports what the click did: the
# setSurface(surface, mode) call and the pill's state after the subscription
# re-render. Fails loudly (exit 1) on any missing wiring.
_PILL_HARNESS = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');
const paths = process.argv.slice(2); // dom-helpers, descriptors, studio-logic, studio

const dom = new JSDOM(
  '<!doctype html><html><body>'
    + '<div id="studio-top"></div><div id="studio-bays"></div>'
    + '<div id="vowel-charts-grid"></div>'
    + '</body></html>',
  { url: 'http://localhost/#analyze', runScripts: 'dangerously', pretendToBeVisual: true },
);
const { window } = dom;

// Recording stub for the shared per-surface gender-prefs resolver: effective()
// serves the current flag, setSurface() records the write, flips the flag and
// notifies (the optimistic-update contract of the real gender-prefs.js).
const state = { on: true };
const calls = [];
const subscribers = [];
window.vaGenderPrefs = {
  effective: () => state.on,
  setSurface: (surface, mode) => {
    calls.push([surface, mode]);
    state.on = mode === 'on';
    subscribers.forEach((fn) => fn());
    return Promise.resolve();
  },
  subscribe: (fn) => subscribers.push(fn),
};

for (const p of paths) {
  const s = window.document.createElement('script');
  s.textContent = fs.readFileSync(p, 'utf8');
  window.document.body.appendChild(s);
}

const metric = (key, label, value, unit) => ({
  key, label, category: 'primary', value, unit,
  formatted_value: value + ' ' + unit, classification: 'feminine',
  tooltip: '', extras: {},
});
window.VocalAnalyzerStudio.render({
  metrics: [
    metric('f0', 'Median pitch', 200, 'Hz'),
    metric('formant_dispersion', 'Formant dispersion', 1200, 'Hz'),
  ],
  ranges: {},
  targets: {},
});

const pillOn = window.document.querySelector('#studio-top button[role="switch"]');
if (!pillOn) throw new Error('gender-coding pill not rendered');
const before = {
  checked: pillOn.getAttribute('aria-checked'),
  text: pillOn.textContent,
};

pillOn.dispatchEvent(new window.MouseEvent('click', { bubbles: true }));

const pillAfter = window.document.querySelector('#studio-top button[role="switch"]');
console.log(JSON.stringify({
  before,
  calls,
  after: pillAfter
    ? { checked: pillAfter.getAttribute('aria-checked'), text: pillAfter.textContent }
    : null,
}));
"""


def test_gender_pill_click_writes_the_studio_surface_override(tmp_path: Path) -> None:
    """Clicking the pill must fire toggleGenderCoding → setSurface('studio', …).

    This was a latent bug: studio's old local el() had no ``on`` branch, so the
    pill (a role="switch" with full ARIA, mirroring Home's working equivalent)
    silently dropped its click handler and was inert. The shared vaDom.el wired
    it live — this drives a real jsdom click to pin that behavior, including
    the subscription re-render flipping the pill to its new state.
    """
    _require_dom_runtime()
    harness = tmp_path / "harness.cjs"
    harness.write_text(_PILL_HARNESS, encoding="utf-8")
    env = dict(os.environ)
    env["NODE_PATH"] = str(WEB_GOLDEN_NODE_MODULES)
    scripts = [
        STATIC_DIR / "dom-helpers.js",
        STATIC_DIR / "descriptors.js",
        STATIC_DIR / "studio-logic.js",
        STATIC_DIR / "studio.js",
    ]
    result = subprocess.run(
        ["node", str(harness), *[str(REPO_ROOT / s) for s in scripts]],
        capture_output=True,
        text=True,
        timeout=120,
        env=env,
        check=False,
    )
    assert result.returncode == 0, f"node harness failed:\n{result.stdout}\n{result.stderr}"
    out = json.loads(result.stdout.strip())

    # Rendered on: the switch reflects the effective flag.
    assert out["before"]["checked"] == "true"
    assert "on" in out["before"]["text"]

    # The click reached the handler and wrote THIS page's override.
    assert out["calls"] == [["studio", "off"]]

    # The prefs notify re-rendered the take with the pill flipped off.
    assert out["after"] is not None
    assert out["after"]["checked"] == "false"
    assert "off" in out["after"]["text"]


# Boots studio.js under jsdom with a mutable resonance-unit pref, renders a
# dispersion headline, flips the unit and fires the vaPrefs subscriber, then
# fires it again with the SAME unit — reporting the headline text at each step
# and whether a guard-marker survived the same-unit notify (proving the
# lastResonanceUnit guard short-circuits the re-render).
_RESONANCE_UNIT_HARNESS = r"""
const fs = require('fs');
const { JSDOM } = require('jsdom');
// paths: dom-helpers, descriptors, settings-logic, studio-logic, studio
const paths = process.argv.slice(2);

const dom = new JSDOM(
  '<!doctype html><html><body>'
    + '<div id="studio-top"></div><div id="studio-bays"></div>'
    + '<div id="vowel-charts-grid"></div>'
    + '</body></html>',
  { url: 'http://localhost/#analyze', runScripts: 'dangerously', pretendToBeVisual: true },
);
const { window } = dom;

// Mutable resonance-unit pref + a manual subscriber list (the shared prefs
// store contract: get() returns the cached prefs, subscribe(fn) registers a
// change listener). studio.js subscribes at load and re-renders on a unit flip.
const prefState = { unit: 'vtl_cm' };
const prefsSubs = [];
window.vaPrefs = {
  get: () => ({ display: { resonance_unit: prefState.unit } }),
  subscribe: (fn) => { prefsSubs.push(fn); return () => {}; },
};
function firePrefs() { prefsSubs.slice().forEach((fn) => fn()); }

// Gender coding holds ON and unchanging so it never triggers its own re-render.
window.vaGenderPrefs = { effective: () => true, subscribe: () => () => {} };

for (const p of paths) {
  const s = window.document.createElement('script');
  s.textContent = fs.readFileSync(p, 'utf8');
  window.document.body.appendChild(s);
}

const metric = (key, label, value, unit) => ({
  key, label, category: 'primary', value, unit,
  formatted_value: value + ' ' + unit, classification: 'feminine',
  tooltip: '', extras: {},
});
window.VocalAnalyzerStudio.render({
  metrics: [
    metric('f0', 'Median pitch', 200, 'Hz'),
    metric('formant_dispersion', 'Formant dispersion', 1200, 'Hz'),
  ],
  ranges: {},
  targets: {},
});

const top = window.document.getElementById('studio-top');
const initial = top.textContent;

// Flip the unit and fire the prefs subscriber -> the headline re-renders in Hz.
prefState.unit = 'dispersion_hz';
firePrefs();
const afterFlip = top.textContent;

// Mark the freshly-rendered subtree, then fire again with the SAME unit: the
// lastResonanceUnit guard must short-circuit (no rebuild), so the marker
// survives. A regression that dropped the guard would rebuild and wipe it (and
// loop on every unrelated prefs notification).
top.firstElementChild.setAttribute('data-guard-marker', 'kept');
firePrefs();
const markerSurvived = !!top.querySelector('[data-guard-marker="kept"]');

console.log(JSON.stringify({ initial, afterFlip, markerSurvived }));
"""


def test_resonance_unit_pref_flips_the_headline_and_guards_the_rerender(
    tmp_path: Path,
) -> None:
    """studio.js honors display.resonance_unit and guards its re-render.

    keyNumber renders the formant-dispersion headline through vaSettingsLogic:
    1200 Hz shows as 14.6 cm under vtl_cm. A live unit flip (a Settings display
    change, delivered via the shared vaPrefs notification) re-renders the take
    so the headline swaps to 1200 Hz — but the lastResonanceUnit guard must
    stop the SAME shared notification (fired for unrelated prefs / gender flips)
    from looping or double-rendering: a same-unit notify leaves the rendered
    subtree untouched.
    """
    _require_dom_runtime()
    harness = tmp_path / "harness.cjs"
    harness.write_text(_RESONANCE_UNIT_HARNESS, encoding="utf-8")
    env = dict(os.environ)
    env["NODE_PATH"] = str(WEB_GOLDEN_NODE_MODULES)
    scripts = [
        STATIC_DIR / "dom-helpers.js",
        STATIC_DIR / "descriptors.js",
        STATIC_DIR / "settings-logic.js",
        STATIC_DIR / "studio-logic.js",
        STATIC_DIR / "studio.js",
    ]
    result = subprocess.run(
        ["node", str(harness), *[str(REPO_ROOT / s) for s in scripts]],
        capture_output=True,
        text=True,
        timeout=120,
        env=env,
        check=False,
    )
    assert result.returncode == 0, f"node harness failed:\n{result.stdout}\n{result.stderr}"
    out = json.loads(result.stdout.strip())

    # vtl_cm: 1200 Hz -> 17500/1200 = 14.6 cm (the derived display unit).
    assert "14.6" in out["initial"], "resonance headline did not render in cm under vtl_cm"
    assert "cm" in out["initial"]

    # The live flip re-rendered the headline back to the source-of-truth Hz.
    assert "1200" in out["afterFlip"], "unit flip did not re-render the headline in Hz"
    assert "14.6" not in out["afterFlip"], "the cm headline survived a flip to dispersion_hz"

    # The same-unit notify was guarded: the marked subtree was not rebuilt.
    assert out["markerSurvived"] is True, (
        "a same-unit prefs notification rebuilt Studio — the lastResonanceUnit "
        "guard is not short-circuiting the re-render"
    )

