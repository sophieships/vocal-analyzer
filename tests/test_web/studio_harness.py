"""The jsdom runner behind the Studio detail-pane tests (test_studio_static.py).

``_STUDIO_HARNESS`` renders takes into a jsdom window with web/app/studio/studio.ts and
drives each named scenario. ``run_studio`` runs a set of scenarios in one node process and
returns what each one observed, keyed by name.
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
WORKER_URL_HOOKS = REPO_ROOT / "tests" / "web_golden" / "worker-url.mjs"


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


# Runs named Studio scenarios in one node process and prints {scenario: result}.
# Each scenario gets a fresh jsdom window and fresh copies of the web/app modules
# (their require.cache entries are dropped), so studio.ts's subscriptions, last
# rendered take and docs links, and the prefs stubs a scenario installs, never
# leak into the next one. A scenario installs its stubs before loading studio.ts,
# which subscribes to prefs and gender-prefs at load. The window is closed after
# each scenario. argv[2] maps the scenarios to run to their input.
_STUDIO_HARNESS = r"""
const { JSDOM } = require('jsdom');
const fs = require('fs');
const path = require('path');

const appDir = path.resolve('web/app');
const inputs = JSON.parse(process.argv[2]);

function freshWindow() {
  for (const key of Object.keys(require.cache)) {
    if (key.startsWith(appDir + path.sep)) delete require.cache[key];
  }
  const dom = new JSDOM(
    '<!doctype html><html><body>'
      + '<div id="studio-top"></div><div id="studio-bays"></div>'
      + '<div id="vowel-charts-grid">'
      + '<div id="vowel-space-panel" hidden><div id="vowel-space-host"></div></div>'
      + '<div id="vowel-bars-panel" hidden><div id="vowel-bars-host"></div></div>'
      + '</div>'
      + '</body></html>',
    { url: 'http://localhost/#studio', runScripts: 'dangerously', pretendToBeVisual: true },
  );
  const { window } = dom;
  Object.assign(globalThis, {window, document: window.document,
    getComputedStyle: window.getComputedStyle.bind(window), DOMParser: window.DOMParser});
  return window;
}

const load = (name) => require(path.join(appDir, name));

// Gender coding held on and unchanging, so it never triggers its own re-render.
function genderCodingOn() {
  Object.assign(load('gender-prefs.ts').genderPrefs,
    { effective: () => true, subscribe: () => () => {} });
}

const metric = (key, label, value, unit) => ({
  key, label, category: 'primary', value, unit,
  formatted_value: value + ' ' + unit, classification: 'feminine',
  tooltip: '', extras: {},
});

// Renders each named report and records what the caller's probe reads from the page.
function renderReports(window, reports, probe) {
  genderCodingOn();
  const {studio} = load('studio/studio.ts');
  const out = {};
  for (const [name, reportPath] of Object.entries(reports)) {
    studio.render(JSON.parse(fs.readFileSync(reportPath, 'utf-8')));
    out[name] = probe(window.document);
  }
  return out;
}

const SCENARIOS = {
  // Flips the resonance-unit pref and fires the prefs subscriber, then fires it
  // again with the SAME unit, reporting the headline text at each step and
  // whether a guard marker survived the same-unit notify (the lastResonanceUnit
  // guard short-circuits the re-render).
  resonance(window) {
    const {prefs} = load('prefs.ts');
    const prefState = { unit: 'vtl_cm' };
    const prefsSubs = [];
    Object.assign(prefs, {
      get: () => ({ display: { resonance_unit: prefState.unit } }),
      subscribe: (fn) => { prefsSubs.push(fn); return () => {}; },
    });
    const firePrefs = () => prefsSubs.slice().forEach((fn) => fn());
    genderCodingOn();
    const {studio} = load('studio/studio.ts');

    studio.render({
      metrics: [
        metric('f0', 'Median pitch', 200, 'Hz'),
        metric('formant_dispersion', 'Formant dispersion', 1200, 'Hz'),
      ],
      ranges: {},
      targets: {},
    });
    const top = window.document.getElementById('studio-top');
    const initial = top.textContent;

    prefState.unit = 'dispersion_hz';
    firePrefs();
    const afterFlip = top.textContent;

    // A regression that dropped the guard would rebuild and wipe the marker (and
    // loop on every unrelated prefs notification).
    top.firstElementChild.setAttribute('data-guard-marker', 'kept');
    firePrefs();
    const markerSurvived = !!top.querySelector('[data-guard-marker="kept"]');
    return { initial, afterFlip, markerSurvived };
  },

  // Renders a take whose metrics all carry an explanation, hands Studio the user
  // guide's links and opens each Explain sheet; reports each patch-bay cell's
  // explanation text and links.
  readMore(window) {
    genderCodingOn();
    const {studio} = load('studio/studio.ts');
    const explained = (key, label, family) => ({
      key, label, family, category: 'secondary', value: 1, unit: 'Hz',
      formatted_value: '1 Hz', tooltip: label + ' explained.', extras: {},
    });
    studio.render({
      metrics: [
        explained('f0', 'Median pitch', 'Pitch'),
        explained('pitch_range', 'Pitch range', 'Pitch'),
        explained('jitter_local', 'Local jitter', 'Weight & quality'),
        explained('shimmer_local', 'Local shimmer', 'Weight & quality'),
      ],
      ranges: {},
      targets: {},
    });
    studio.setDocsLinks({
      f0: '/docs/pitch#median-f0',
      jitter_local: '/docs/voice-quality#perturbation-measures',
    });
    return [...window.document.querySelectorAll('#studio-bays .cell')].map((cell) => {
      const info = cell.querySelector('button.va-explain');
      info.focus();
      info.click();
      const sheet = window.document.querySelector('[role="dialog"]');
      const read = {
        explain: info.getAttribute('aria-label'),
        title: sheet.querySelector('h2').textContent,
        text: sheet.querySelector('.va-sheet__body').textContent,
        evidence: sheet.querySelector('.va-evidence__label')?.textContent ?? null,
        lit: [...sheet.querySelectorAll('[data-lit]')].map((step) => step.dataset.tier),
        links: [...sheet.querySelectorAll('a')].map((a) => ({
          text: a.textContent, href: a.getAttribute('href'), target: a.getAttribute('target'),
        })),
      };
      const escape = new window.KeyboardEvent('keydown', { key: 'Escape', bubbles: true });
      window.document.dispatchEvent(escape);
      read.closed = !window.document.querySelector('[role="dialog"]');
      read.focusBack = window.document.activeElement === info;
      return read;
    });
  },

  // The metrics each report lists under Not measured.
  browserReports(window, reports) {
    return renderReports(window, reports, (doc) => [...doc.querySelectorAll(
      '#studio-bays [data-block="not_measured"] li[data-metric]',
    )].map((item) => item.dataset.metric));
  },

  // The lines of each report's recording-quality note (null when Studio renders
  // none) and whether the verdict block holds that note.
  recordingQuality(window, reports) {
    return renderReports(window, reports, (doc) => {
      const note = doc.querySelector('[data-block="recording_quality"]');
      return {
        lines: note ? Array.from(note.querySelectorAll('li'), (li) => li.textContent) : null,
        inVerdict: !!doc.querySelector('[data-block="verdict"] [data-block="recording_quality"]'),
        page: doc.body.textContent,
      };
    });
  },

  // Renders a take with a recording genderPrefs stub, clicks the gender-coding
  // pill, and reports the setSurface(surface, mode) call, the pill's state after
  // the subscription re-render, and how the .reveal blocks settle. Runs last:
  // its wait for the reveal timeout also covers the timeouts earlier scenarios
  // left on their closed windows.
  pill(window) {
    const {genderPrefs} = load('gender-prefs.ts');
    // effective() serves the current flag; setSurface() records the write, flips
    // the flag and notifies (the optimistic-update contract of gender-prefs.ts).
    const state = { on: true };
    const calls = [];
    const subscribers = [];
    Object.assign(genderPrefs, {
      effective: () => state.on,
      setSurface: (surface, mode) => {
        calls.push([surface, mode]);
        state.on = mode === 'on';
        subscribers.forEach((fn) => fn());
        return Promise.resolve();
      },
      subscribe: (fn) => subscribers.push(fn),
    });
    const {studio} = load('studio/studio.ts');

    studio.render({
      metrics: [
        metric('f0', 'Median pitch', 200, 'Hz'),
        metric('formant_dispersion', 'Formant dispersion', 1200, 'Hz'),
      ],
      ranges: {
        pitch: {masculine: {low: 85, high: 145}, androgynous: {low: 145, high: 175},
          feminine: {low: 175, high: 255}},
        formant_dispersion: {masculine: {low: 950, high: 1080},
          androgynous: {low: 1080, high: 1160}, feminine: {low: 1160, high: 1300}},
      },
      targets: {},
    });

    const doc = window.document;
    const view = () => ({
      spectrumTracks: doc.querySelectorAll('#studio-top .spec').length,
      text: doc.getElementById('studio-top').textContent,
    });
    const reveals = (id) => doc.querySelectorAll('#' + id + ' .reveal').length;
    const topRevealsBeforeAnimationEnd = reveals('studio-top');
    doc.querySelectorAll('#studio-top .reveal').forEach((node) => {
      node.dispatchEvent(new window.Event('animationend'));
    });
    const topRevealsAfterAnimationEnd = reveals('studio-top');
    const bayRevealsBeforeTimeout = reveals('studio-bays');
    const viewOn = view();

    const pillOn = doc.querySelector('#studio-top button[role="switch"]');
    if (!pillOn) throw new Error('gender-coding pill not rendered');
    const before = { checked: pillOn.getAttribute('aria-checked'), text: pillOn.textContent };
    pillOn.dispatchEvent(new window.MouseEvent('click', { bubbles: true }));
    const pillAfter = doc.querySelector('#studio-top button[role="switch"]');
    const viewOff = view();

    return new Promise((resolve) => setTimeout(() => resolve({
      before,
      calls,
      after: pillAfter
        ? { checked: pillAfter.getAttribute('aria-checked'), text: pillAfter.textContent }
        : null,
      viewOn,
      viewOff,
      topRevealsBeforeAnimationEnd,
      topRevealsAfterAnimationEnd,
      bayRevealsBeforeTimeout,
      revealsAfterTimeout: reveals('studio-top') + reveals('studio-bays'),
    }), 950));
  },
};

(async () => {
  const out = {};
  for (const [name, scenario] of Object.entries(SCENARIOS)) {
    if (!(name in inputs)) continue;
    const window = freshWindow();
    try {
      out[name] = await scenario(window, inputs[name]);
    } finally {
      window.close();
    }
  }
  process.stdout.write(JSON.stringify(out));
})().catch((e) => { process.stderr.write((e && e.stack) || String(e)); process.exit(1); });
"""


def run_studio(workdir: Path, inputs: dict[str, object]) -> dict:
    """Run the named Studio scenarios in one node process and return their results."""
    _require_dom_runtime()
    harness = workdir / "studio_harness.cjs"
    harness.write_text(_STUDIO_HARNESS, encoding="utf-8")
    env = dict(os.environ)
    env["NODE_PATH"] = str(WEB_GOLDEN_NODE_MODULES)
    result = subprocess.run(
        [
            "node",
            "--import",
            "tsx",
            "--import",
            str(WORKER_URL_HOOKS),
            str(harness),
            json.dumps(inputs),
        ],
        capture_output=True,
        text=True,
        timeout=120,
        env=env,
        check=False,
    )
    assert result.returncode == 0, (
        f"Studio DOM harness failed:\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )
    assert result.stderr == "", f"Studio DOM harness wrote to stderr:\n{result.stderr}"
    out = json.loads(result.stdout)
    assert set(out) == set(inputs)
    return out
