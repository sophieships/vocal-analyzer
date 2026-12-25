// jsdom harness for first run (web/app/first-run.ts): boots the real app shell over the installed
// server's API with a config that has no goal profile chosen unless the scenario's `config`
// overrides it, runs each named scenario's steps, and prints what first run and the page under it
// showed at boot, after each step with a `snap` name and at the end, as JSON, for
// tests/test_web/test_first_run_dom.py to assert on.
//
// Usage: node first_run.mjs <scenario> [<scenario> ...]

import { readFileSync, writeFileSync } from 'node:fs';

import { VirtualConsole } from 'jsdom';

import { bootAppShell, exitOnUnhandledRejection } from './app-shell.mjs';
import { bootBodyKey, defaultBootBodies, jsonResponse } from './boot-fetch.mjs';

exitOnUnhandledRejection();

// jsdom queues hashchange as a task, so each round yields to timers as well as to promises.
async function drain(rounds = 12) {
  for (let i = 0; i < rounds; i += 1) {
    await new Promise((r) => setTimeout(r, 0));
    await new Promise((r) => setImmediate(r));
  }
}

const text = (node) => (node ? node.textContent : null);

function snapshot(doc, window, server) {
  const root = doc.querySelector('.va-first-run');
  const page = {
    hash: window.location.hash,
    hidesThePage: doc.documentElement.hasAttribute('data-first-run'),
    configUpdates: server.updates.slice(),
    skippedHere: window.localStorage.getItem('va-first-run'),
    uploadPresses: server.uploadPresses,
    reading: text(doc.getElementById('reading-name')),
    goalNotice: text(doc.querySelector('#goal-notice .va-notice__title')),
    provenance: text(doc.querySelector('[data-block="report-profile"]')),
    heroBands: [...doc.querySelectorAll('.va-reading__heroes .va-band-scale')].map(
      (scale) => scale.querySelector('.bs-band') !== null
    ),
    readingActions: [...doc.querySelectorAll('.va-reading__actions[data-place="head"] button')].map(
      text
    ),
    libraryRows: [...doc.querySelectorAll('#studio-library .va-row__main')].map((row) =>
      text(row.querySelector('.va-row__name'))
    ),
  };
  if (!root || !root.isConnected) return { open: false, ...page };
  const heading = root.querySelector('h1');
  const footer = root.querySelector('.va-first-run__foot');
  const body = root.querySelector('.va-first-run__body');
  return {
    open: true,
    ...page,
    stepOf: text(body.querySelector(':scope > .va-caption')),
    heading: text(heading),
    headingFocused: doc.activeElement === heading,
    stepper: [...root.querySelectorAll('.va-stepper li')].map(text),
    topButtons: [...root.querySelectorAll('.va-first-run__top button')].map(text),
    lead: [...body.querySelectorAll(':scope > p.va-body')].map(text),
    radios: [...root.querySelectorAll('[role="radio"]')].map((radio) => ({
      label: text(radio.querySelector('.va-radio__label')),
      caption: text(radio.querySelector('.va-radio__caption')),
      checked: radio.getAttribute('aria-checked'),
    })),
    examples: [...root.querySelectorAll('.va-first-run__examples .va-band-scale')].map((scale) => ({
      value: text(scale.querySelector('.bs-value')),
      band: scale.querySelector('.bs-band') !== null,
      fills: scale.querySelector('.bs-band[data-inside]') !== null,
      distanceLine: scale.querySelector('.bs-connector') !== null,
    })),
    exampleCaptions: [...root.querySelectorAll('.va-first-run__examples > p')].map(text),
    facts: [...root.querySelectorAll('.va-first-run__facts > div')].map((fact) => [
      text(fact.querySelector('dt')),
      text(fact.querySelector('dd')),
    ]),
    factHosts: [...root.querySelectorAll('.va-first-run__facts .va-host')].map(text),
    guideLinks: [...body.querySelectorAll(':scope > a')].map((link) => ({
      text: text(link),
      href: link.getAttribute('href'),
      target: link.getAttribute('target'),
      name: link.getAttribute('aria-label'),
    })),
    startChoices: [...root.querySelectorAll('.va-start-choice')].map((choice) => [
      text(choice.querySelector('.va-start-choice__title')),
      text(choice.querySelector('.va-start-choice__caption')),
    ]),
    bodyNotes: [...body.querySelectorAll(':scope > p.va-caption')].slice(1).map(text),
    footer: [...footer.querySelectorAll('button')].map((button) => ({
      label: text(button),
      disabled: button.disabled,
    })),
    footerNotes: [...footer.querySelectorAll(':scope > p')].map(text),
    status: text(footer.querySelector('.va-save')),
  };
}

function buttonNamed(doc, label) {
  const found = [...doc.querySelectorAll('.va-first-run button')].find(
    (node) => node.textContent === label
  );
  if (!found) throw new Error(`first run shows no button named ${label}`);
  return found;
}

async function runStep(window, step) {
  const doc = window.document;
  if (step.press) buttonNamed(doc, step.press).click();
  else if (step.radio) {
    [...doc.querySelectorAll('.va-first-run [role="radio"]')]
      .find((node) => node.querySelector('.va-radio__label').textContent === step.radio)
      .click();
  } else if (step.start) {
    [...doc.querySelectorAll('.va-start-choice')]
      .find((node) => node.querySelector('.va-start-choice__title').textContent === step.start)
      .click();
  } else if (step.route) {
    window.location.hash = step.route;
  } else if (step.settingsRerun) {
    [...doc.querySelectorAll('#settings-view button')]
      .find((node) => node.textContent === 'Run first-time setup again')
      .click();
  }
  await drain();
}

// The server's config and preferences for one scenario. A PUT to /config is recorded and applied
// the way the server applies it: saving goal_profile marks it chosen.
function fakeServer(scenario) {
  const bodies = defaultBootBodies();
  Object.assign(
    bodies.config,
    {
      goal_profile: 'custom_tracking_only',
      goal_profile_chosen: false,
      goal_profile_origin: 'tracking_default',
      show_classification: false,
    },
    scenario.config || {}
  );
  Object.assign(bodies.preferences, scenario.preferences || {});
  const server = { bodies, updates: [], uploadPresses: 0, failSaves: Boolean(scenario.failSaves) };
  server.fetch = async (input, init = {}) => {
    const url = typeof input === 'string' ? input : input.url;
    const key = bootBodyKey(url);
    if (key === 'config' && init.method === 'PUT') {
      const update = JSON.parse(init.body);
      server.updates.push(update);
      if (server.failSaves) return jsonResponse({ detail: 'the disk is full' }, 500);
      Object.assign(bodies.config, update);
      if ('goal_profile' in update)
        Object.assign(bodies.config, { goal_profile_chosen: true, goal_profile_origin: null });
      return jsonResponse(bodies.config);
    }
    if (key === 'preferences' && scenario.failPreferences)
      return jsonResponse({ detail: 'the file could not be read' }, 500);
    if (key) return jsonResponse(bodies[key]);
    // The sample recording's stored files, which the app resolves against the page.
    const sample = url.match(/\/sample\/(reading\.json)$/);
    if (sample)
      return new Response(
        readFileSync(new URL(`../../web/app/sample/${sample[1]}`, import.meta.url))
      );
    throw new Error(`first_run harness has no route for ${url}`);
  };
  return server;
}

async function run(scenario) {
  const virtualConsole = new VirtualConsole();
  const errors = [];
  virtualConsole.on('jsdomError', (err) => errors.push(`[jsdom] ${err.message}`));
  virtualConsole.on('error', (...args) =>
    errors.push(`[console.error] ${args.map(String).join(' ')}`)
  );
  const server = fakeServer(scenario);
  const dom = await bootAppShell({
    url: (scenario.origin || 'http://localhost') + '/index.html#' + (scenario.hash || ''),
    virtualConsole,
    beforeParse(window) {
      window.fetch = server.fetch;
      window.EventSource = class {
        addEventListener() {}
        close() {}
      };
      window.HTMLMediaElement.prototype.pause = function () {};
      window.HTMLMediaElement.prototype.load = function () {};
      if (scenario.skippedHere) window.localStorage.setItem('va-first-run', 'skipped');
    },
  });
  const { window } = dom;
  window.document.getElementById('upload-btn').addEventListener('click', () => {
    server.uploadPresses += 1;
  });
  await drain();
  const snaps = { boot: snapshot(window.document, window, server) };
  for (const step of scenario.steps || []) {
    await runStep(window, step);
    if (step.snap) snaps[step.snap] = snapshot(window.document, window, server);
  }
  return { ...snaps, end: snapshot(window.document, window, server), errors };
}

const PICK_FEMININE = [{ radio: 'Feminine reference', snap: 'chosen' }];
const TO_STEP_4 = [
  ...PICK_FEMININE,
  { press: 'Continue', snap: 'step2' },
  { press: 'Continue', snap: 'step3' },
  { press: 'Continue', snap: 'step4' },
];

const SCENARIOS = {
  walk_through: {
    steps: [
      ...TO_STEP_4,
      { press: 'Back', snap: 'back' },
      { press: 'Continue' },
      { press: 'Go to Practice instead' },
    ],
  },
  on_another_host: {
    origin: 'https://studio-mac.tail1234.ts.net',
    steps: [...PICK_FEMININE, { press: 'Continue' }, { press: 'Continue', snap: 'step3' }],
  },
  skip_on_step_1: { steps: [{ press: 'Skip setup' }] },
  skip_on_step_2: { steps: [...PICK_FEMININE, { press: 'Continue' }, { press: 'Skip setup' }] },
  skip_on_step_3: {
    steps: [
      ...PICK_FEMININE,
      { press: 'Continue' },
      { press: 'Continue' },
      { press: 'Skip setup' },
    ],
  },
  skip_save_fails: { failSaves: true, steps: [{ press: 'Skip setup' }] },
  androgynous_step_2: { steps: [{ radio: 'Androgynous reference' }, { press: 'Continue' }] },
  tracking_only: {
    steps: [
      { radio: 'Tracking only' },
      { press: 'Continue', snap: 'step2' },
      { press: 'Continue' },
      { press: 'Continue', snap: 'step4' },
    ],
  },
  practice_live: { hash: 'practice', steps: [...TO_STEP_4, { start: 'Practice live' }] },
  analyze_a_recording: { steps: [...TO_STEP_4, { start: 'Analyze a recording' }] },
  open_the_sample: { steps: [...TO_STEP_4, { start: 'Open sample recording' }] },
  sample_link: { hash: 'recordings/sample' },
  profile_save_fails: {
    failSaves: true,
    steps: [...PICK_FEMININE, { press: 'Continue' }, { press: 'Continue' }, { press: 'Continue' }],
  },
  chosen: {
    config: {
      goal_profile: 'feminine_reference',
      goal_profile_chosen: true,
      goal_profile_origin: null,
    },
  },
  legacy_default: {
    config: { goal_profile: 'feminine_reference', goal_profile_origin: 'legacy_default' },
    hash: 'recordings',
  },
  skipped_in_this_browser: { skippedHere: true },
  rerun_from_settings: {
    config: {
      goal_profile: 'feminine_reference',
      goal_profile_chosen: true,
      goal_profile_origin: null,
    },
    hash: 'settings',
    steps: [{ settingsRerun: true, snap: 'opened' }, { press: 'Skip setup' }],
  },
  preferences_unreadable: { failPreferences: true },
  rerun_with_a_custom_band: {
    config: {
      goal_profile: 'feminine_reference',
      goal_profile_chosen: true,
      goal_profile_origin: null,
    },
    preferences: { target_overrides: { pitch: { low: 180, high: 220 } } },
    hash: 'settings',
    steps: [
      { settingsRerun: true, snap: 'opened' },
      { radio: 'Masculine reference' },
      { press: 'Continue', snap: 'step2' },
    ],
  },
};

// The result goes to a file, not stdout: process.exit() drops whatever a full pipe has
// not yet taken, and page or worker output could land inside the JSON.
const [outPath, ...names] = process.argv.slice(2);
const out = {};
for (const name of names) {
  if (!SCENARIOS[name]) throw new Error(`no first-run scenario named ${name}`);
  out[name] = await run(SCENARIOS[name]);
}
writeFileSync(outPath, JSON.stringify(out));
process.exit(0);
