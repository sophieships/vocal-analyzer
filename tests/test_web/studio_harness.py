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

from tests.helpers.optional_dependencies import skip_or_fail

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
    if shutil.which("node") is None:
        skip_or_fail("node is required for the Studio DOM tests", flag="VOCAL_REQUIRE_GOLDEN")
    if not (WEB_GOLDEN_NODE_MODULES / "jsdom").exists():
        skip_or_fail(
            "tests/web_golden/node_modules/jsdom is missing — "
            "run 'make web-golden-install' to install jsdom",
            flag="VOCAL_REQUIRE_GOLDEN",
        )


# Runs named Studio scenarios in one node process and prints {scenario: result}.
# Each scenario gets a fresh jsdom window and fresh copies of the web/app modules
# (their require.cache entries are dropped), so studio.ts's subscriptions, last
# rendered take and docs links, and the prefs stubs a scenario installs, never
# leak into the next one. A scenario installs its stubs before loading studio.ts,
# which subscribes to prefs at load. The window is closed after
# each scenario. argv[2] maps the scenarios to run to their input.
_STUDIO_HARNESS = r"""
const { JSDOM } = require('jsdom');
const fs = require('fs');
const path = require('path');

const appDir = path.resolve('web/app');
const installDialogStub = require(path.resolve('tests/web_golden/dialog-stub.cjs'));
const inputs = JSON.parse(process.argv[2]);

function freshWindow() {
  for (const key of Object.keys(require.cache)) {
    if (key.startsWith(appDir + path.sep)) delete require.cache[key];
  }
  const dom = new JSDOM(
    '<!doctype html><html><body>'
      + '<div id="dashboard"><div id="studio-top"></div>'
      + '<section id="studio-measurements" hidden></section></div>'
      + '</body></html>',
    { url: 'http://localhost/#recordings', runScripts: 'dangerously', pretendToBeVisual: true },
  );
  const { window } = dom;
  installDialogStub(window);
  // jsdom has no layout; the scroll positions the page asks for are recorded instead.
  window.scrolls = [];
  window.scrollTo = (x, y) => { window.scrolls.push(y); };
  Object.assign(globalThis, {window, document: window.document,
    getComputedStyle: window.getComputedStyle.bind(window), DOMParser: window.DOMParser});
  return window;
}

const load = (name) => require(path.join(appDir, name));

const metric = (key, label, value, unit) => ({
  key, label, category: 'primary', value, unit,
  formatted_value: value + ' ' + unit, classification: 'feminine',
  tooltip: '', extras: {},
});

// Renders each named report and records what the caller's probe reads from the page.
function renderReports(window, reports, probe) {
  const {studio} = load('studio/studio.ts');
  const out = {};
  for (const [name, reportPath] of Object.entries(reports)) {
    studio.render(JSON.parse(fs.readFileSync(reportPath, 'utf-8')));
    out[name] = probe(window.document);
  }
  return out;
}

// The demo profile (pitch 165-255 Hz, resonance 1175-1300 Hz, expressiveness
// 3.0-6.0 ST) and a take inside, near and outside it: pitch 200 Hz is inside, resonance
// 1315 Hz is 15 Hz over (within the 1-semitone near margin), expressiveness 2.0 ST is 1 ST
// under (beyond its 0.5 ST margin).
const DEMO_TAKE = {
  metrics: [
    { ...metric('f0', 'Median pitch', 200, 'Hz'), family: 'Pitch',
      tooltip: 'Median pitch explained.' },
    { ...metric('pitch_range', 'Pitch range', 9, 'ST'), family: 'Pitch', category: 'secondary' },
    { ...metric('pitch_expressiveness', 'Expressiveness', 2.0, 'ST'), family: 'Pitch',
      category: 'secondary',
      tooltip: 'Expressiveness explained.' },
    { ...metric('formant_dispersion', 'Formant dispersion', 1315, 'Hz'), family: 'Resonance',
      tooltip: 'Formant dispersion explained.' },
    { ...metric('hnr_db', 'HNR (Voice Clarity)', 18, 'dB'), family: 'Weight & quality',
      category: 'secondary' },
  ],
  ranges: {
    pitch: {masculine: {low: 85, high: 145}, androgynous: {low: 145, high: 175},
      feminine: {low: 175, high: 255}},
    formant_dispersion: {masculine: {low: 950, high: 1080},
      androgynous: {low: 1080, high: 1160}, feminine: {low: 1160, high: 1300}},
  },
  targets: { pitch: {low: 165, high: 255}, resonance: {low: 1175, high: 1300},
    expressiveness: {low: 3.0, high: 6.0} },
  near_margins: { pitch: 1, resonance: 1, expressiveness: 0.5 },
  presented_profile: { key: 'feminine_reference', display_name: 'Feminine reference' },
  unavailable: [],
};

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
    const {studio} = load('studio/studio.ts');

    studio.render({
      metrics: [
        metric('f0', 'Median pitch', 200, 'Hz'),
        metric('formant_dispersion', 'Formant dispersion', 1200, 'Hz'),
      ],
      ranges: {},
      targets: {resonance: {low: 1000, high: 1100}},
    });
    const top = window.document.getElementById('studio-top');
    const initial = top.textContent;
    const edges = [...top.querySelectorAll('.va-band-scale[data-metric="resonance"] .bs-edge')]
      .map((edge) => edge.textContent);

    prefState.unit = 'dispersion_hz';
    firePrefs();
    const afterFlip = top.textContent;

    // A regression that dropped the guard would rebuild and wipe the marker (and
    // loop on every unrelated prefs notification).
    top.firstElementChild.setAttribute('data-guard-marker', 'kept');
    firePrefs();
    const markerSurvived = !!top.querySelector('[data-guard-marker="kept"]');
    return { initial, edges, afterFlip, markerSurvived };
  },

  // Renders a take whose metrics all carry an explanation, hands Studio the user
  // guide's links and opens each Explain sheet on All measurements; reports what each
  // row shows and each sheet's explanation text and links.
  readMore(window) {
    const {studio} = load('studio/studio.ts');
    const explained = (key, label, family) => ({
      key, label, family, category: 'secondary', value: 1, unit: 'Hz',
      formatted_value: '1 Hz', tooltip: label + ' explained.', extras: {},
    });
    studio.render({
      metrics: [
        explained('f0', 'Median pitch', 'Pitch'),
        explained('pitch_range', 'Pitch range', 'Pitch'),
        {
          ...explained('voice_quality_perception', 'Voice-quality perception (PVQD)',
            'Weight & quality'),
          extras: { severity: 23.4, uncertainty_mae: 9.1 },
        },
      ],
      ranges: {},
      targets: {},
    });
    studio.setDocsLinks({
      f0: '/docs/pitch#median-f0',
    });
    load('studio/measurements.ts').openMeasurements();
    const page = window.document.getElementById('studio-measurements');
    return [...page.querySelectorAll('button.va-explain')].map((info) => {
      const row = info.closest('.va-measure');
      info.focus();
      info.click();
      const sheet = window.document.querySelector('dialog[open]');
      const read = {
        explain: info.getAttribute('aria-label'),
        cell: row && [...row.children].map((part) => part.textContent),
        title: sheet.querySelector('h2').textContent,
        text: sheet.querySelector('.va-sheet__body').textContent,
        links: [...sheet.querySelectorAll('a')].map((a) => ({
          text: a.textContent, href: a.getAttribute('href'), target: a.getAttribute('target'),
        })),
      };
      sheet.requestClose();
      read.closed = !window.document.querySelector('dialog[open]');
      read.focusBack = window.document.activeElement === info;
      return read;
    });
  },

  // Every metric All measurements shows for the sample reading with a speaker comparison added,
  // by family and in order, each with the guide section its Explain sheet links to.
  guideLinks(window) {
    const {studio} = load('studio/studio.ts');
    const sample = JSON.parse(fs.readFileSync(path.join(appDir, 'sample/reading.json'), 'utf-8'));
    sample.metrics.push({
      ...metric('speaker_similarity', 'Speaker similarity', 0.812, ''),
      family: 'Other', category: 'secondary', tooltip: 'Speaker similarity explained.',
    });
    studio.render(sample);
    studio.setDocsLinks(load('application/catalog.json').docs_links);
    load('studio/measurements.ts').openMeasurements();
    const families = window.document.querySelectorAll('#studio-measurements [data-family]');
    return [...families].map((family) => [
      family.dataset.family,
      [...family.querySelectorAll('div[data-metric].va-measures__scale, li[data-metric]')]
        .map((item) => {
          item.querySelector('button.va-explain').click();
          const sheet = window.document.querySelector('dialog[open]');
          const href = sheet.querySelector('a')?.getAttribute('href') ?? null;
          sheet.requestClose();
          return [item.dataset.metric, href];
        }),
    ]);
  },

  // The metrics each report lists under Not measured.
  browserReports(window, reports) {
    return renderReports(window, reports, (doc) => [...doc.querySelectorAll(
      '#studio-measurements [data-family="Not measured"] li[data-metric]',
    )].map((item) => item.dataset.metric));
  },

  // The lines of each report's recording-quality note (null when Studio renders
  // none) and whether the reading's top holds that note.
  recordingQuality(window, reports) {
    return renderReports(window, reports, (doc) => {
      const note = doc.querySelector('[data-block="recording_quality"]');
      return {
        lines: note ? Array.from(note.querySelectorAll('li'), (li) => li.textContent) : null,
        inReading: !!doc.querySelector('[data-block="reading"] [data-block="recording_quality"]'),
        page: doc.body.textContent,
      };
    });
  },

  // Renders the demo profile's take (pitch inside, resonance near, expressiveness out) and reads
  // the top of the reading.
  reading(window) {
    const {studio} = load('studio/studio.ts');
    studio.setRecording({
      name: 'Harbour reading', date: 'Oct 15', length: '0:24', caption: 'Oct 15, 0:24',
    });
    studio.render(DEMO_TAKE);

    const doc = window.document;
    const top = doc.getElementById('studio-top');
    const view = {
      title: top.querySelector('h1')?.textContent ?? null,
      headline: top.querySelector('.va-reading__headline')?.textContent ?? null,
      provenance: top.querySelector('[data-block="report-profile"]')?.textContent ?? null,
      editBands: top.querySelector('[data-block="report-profile"] a')?.getAttribute('href') ?? null,
      heroes: [...top.querySelectorAll('.va-band-scale[data-size="hero"]')].map((hero) => ({
        label: hero.querySelector('.bs-label').textContent,
        value: hero.querySelector('.bs-value').textContent,
        status: hero.querySelector('.va-status-pill')?.textContent ?? null,
        edges: [...hero.querySelectorAll('.bs-edge')].map((edge) => edge.textContent),
        explain: hero.querySelector('button.va-explain')?.getAttribute('aria-label') ?? null,
      })),
    };
    return { view };
  },

  // A take whose pitch is low confidence: what its hero shows and what its Explain sheet lists.
  lowConfidence(window) {
    const {studio} = load('studio/studio.ts');
    const take = JSON.parse(JSON.stringify(DEMO_TAKE));
    const f0 = take.metrics.find((m) => m.key === 'f0');
    f0.value = 150;
    f0.extras = { confidence: 'low', confidence_reasons: ['short_voiced'] };
    take.metrics.push({ key: 'warning_0', label: 'Warning', category: 'warning', family: 'Other',
      value: null, unit: '', formatted_value: 'Only 2 seconds were voiced.',
      extras: { reason: 'short_voiced' } });
    studio.render(take);
    const doc = window.document;
    const hero = doc.querySelector('#studio-top .va-band-scale[data-metric="pitch"]');
    hero.querySelector('button.va-explain').click();
    const sheet = doc.querySelector('dialog[open]');
    return {
      dot: hero.querySelector('.bs-dot').getAttribute('data-confidence'),
      chip: hero.querySelector('.va-chip')?.textContent ?? null,
      status: hero.querySelector('.va-status-pill').textContent,
      headline: doc.querySelector('#studio-top .va-reading__headline').textContent,
      conditions: [...sheet.querySelectorAll('li')].map((li) => li.textContent).filter(Boolean),
      others: [...doc.querySelectorAll('#studio-top .bs-dot[data-confidence]')].length,
    };
  },

  // All measurements: opened from the reading scrolled to 640 px, what the page shows, then the
  // page's Back (through the history entry it added); then opened again and left by a hash change.
  async measured(window) {
    const {studio} = load('studio/studio.ts');
    const doc = window.document;
    const headers = [];
    studio.setHandlers({
      header: (config) => headers.push(config && config.label),
      back() {}, reanalyze() {}, status() {},
    });
    studio.setRecording({ name: 'Morning take', date: 'Oct 28', length: '5:40', caption: '' });
    studio.render(DEMO_TAKE);
    const page = doc.getElementById('studio-measurements');
    const state = () => ({
      hidden: page.hidden,
      dashboard: doc.getElementById('dashboard').hasAttribute('data-measurements'),
      history: window.history.length,
    });
    const before = state();
    Object.defineProperty(window, 'scrollY', { value: 640, configurable: true });
    const openButton = [...doc.querySelectorAll('#studio-top button')]
      .find((b) => b.textContent === 'All measurements');
    openButton.focus();
    openButton.click();
    const opened = {
      ...state(),
      title: page.querySelector('h1').textContent,
      back: page.querySelector('.va-measures__back').textContent,
      focused: doc.activeElement === page.querySelector('h1'),
      families: [...page.querySelectorAll('[data-family]')].map((f) => ({
        name: f.querySelector('h2').textContent,
        scales: [...f.querySelectorAll('.va-measures__scale')].map((s) => s.dataset.metric),
        rows: [...f.querySelectorAll('.va-measure')]
          .map((r) => [...r.children].map((p) => p.textContent)),
      })),
    };
    const popped = new Promise((resolve) => {
      window.addEventListener('popstate', resolve, { once: true });
    });
    page.querySelector('.va-measures__back').click();
    await popped;
    const closed = { ...state(), focusBack: doc.activeElement === openButton };
    openButton.click();
    window.dispatchEvent(new window.HashChangeEvent('hashchange'));
    return { before, opened, closed, afterHash: state(), headers, scrolls: window.scrolls };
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
