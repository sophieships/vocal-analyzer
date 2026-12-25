// Bundles settings.ts and the application bootstrap into a jsdom window with a
// stubbed application, activates the Settings surface and drains its load, then runs each named
// scenario's steps (a select or field change, a click, an arrow key on a band handle) and reports
// what the page showed after the steps it names and at the end.
const { JSDOM } = require('jsdom');
const installDialogStub = require('../web_golden/dialog-stub.cjs');
const [settingsPath] = process.argv.slice(2);
const scenarios = JSON.parse(process.env.SCENARIOS_JSON);
const path = require('path');
const root = path.resolve(path.dirname(settingsPath), '../..');
const bootstrapPath = path.join(root, 'web/app/application/bootstrap.ts');
const { settle, waitFor, fakeDevice, driveDevice, importBeforeStoreOpens } = require(
  path.join(root, 'tests/test_web/settings-device-fixture.cjs')
);
const { prefsDoc, stubApplication, driveReferences, snapshotSettings } = require(
  path.join(root, 'tests/test_web/settings-page-fixture.cjs')
);
let bundle;

// The control a step names: by aria-label (a band handle) or by the text of its <label> (a
// Select, a Field).
const { labeled: control } = require(path.join(root, 'tests/test_web/settings-page-fixture.cjs'));
const field = (doc, name) => control(doc, name, true);

function buttonNamed(doc, text) {
  const found = Array.from(doc.querySelectorAll('button, [role="radio"]')).find(
    (node) => node.textContent === text && !node.closest('[hidden]')
  );
  if (!found) throw new Error(`no button named ${text}`);
  return found;
}

async function runStep(window, step, faults, held) {
  const doc = window.document;
  if (step.change || step.field) {
    const node = step.field ? field(doc, step.field) : control(doc, step.change);
    if (step.tabTo) node.focus();
    const next = step.tabTo ? field(doc, step.tabTo) : null;
    if (step.value !== undefined) node.value = step.value;
    node.dispatchEvent(new window.Event(step.typing ? 'input' : 'change', { bubbles: true }));
    // Tab picks the next control before change fires, then moves focus to it.
    next?.focus();
  } else if (step.press) {
    buttonNamed(doc, step.press).click();
  } else if (step.undo) {
    // Presses the undo bar's Undo when the bar shows; the snapshots say whether it did.
    const bar = doc.querySelector('.va-undo');
    if (bar && !bar.hidden) buttonNamed(doc, 'Undo').click();
  } else if (step.radio) {
    const radio = Array.from(doc.querySelectorAll('[role="radio"]')).find(
      (node) => node.querySelector('.va-radio__label').textContent === step.radio
    );
    radio.click();
  } else if (step.segment) {
    Array.from(doc.querySelectorAll(`.va-seg[aria-label="${step.of}"] button`))
      .find((node) => node.textContent === step.segment)
      .click();
  } else if (step.headerToggle) {
    window.fixture.theme.toggle();
  } else if (step.key) {
    const node = control(doc, step.on);
    const init = { key: step.key, shiftKey: !!step.shift, bubbles: true };
    node.dispatchEvent(new window.KeyboardEvent('keydown', init));
    node.dispatchEvent(new window.KeyboardEvent('keyup', init));
  } else if (step.route) {
    const changed = new Promise((r) => window.addEventListener('hashchange', r, { once: true }));
    window.location.hash = step.route;
    await changed;
  } else if (step.open) {
    Array.from(doc.querySelectorAll('.va-summary__toggle'))
      .find((node) => node.querySelector('.va-section').textContent === step.open)
      .click();
  } else if (step.offline) {
    Object.defineProperty(window.navigator, 'onLine', { configurable: true, value: false });
    window.dispatchEvent(new window.Event('offline'));
  } else if (step.faults) {
    Object.assign(faults, step.faults);
  } else if (step.release) {
    // Release the outstanding reads and writes.
    faults.hold_config = false;
    faults.hold_sessions = false;
    held.splice(0).forEach((answer) => answer());
  }
  if (step.waitMs) await new Promise((r) => setTimeout(r, step.waitMs));
  // `untilSaved` then waits out any save still in flight: a loaded machine runs the timers late.
  if (step.untilSaved) await waitFor(() => !doc.querySelector('.va-save[data-state="saving"]'));
  await settle(8);
}

async function render(scenario) {
  const dom = new JSDOM('<!doctype html><html><body><div id="settings-view"></div></body></html>', {
    url: 'http://localhost/#practice',
    runScripts: 'dangerously',
    pretendToBeVisual: true,
  });
  const { window } = dom;
  installDialogStub(window);
  const configDoc = {
    goal_profile: scenario.goal_profile || 'feminine_reference',
    goal_profile_chosen: scenario.goal_profile_chosen !== false,
    whisper_model: 'small',
    whisper_backend: scenario.whisper_backend || 'auto',
    supported_models: ['small'],
    supported_backends: ['auto', 'faster-whisper', 'mlx'],
    capabilities: scenario.capabilities === undefined ? null : scenario.capabilities,
    ...(scenario.analysis_settings ? { analysis_settings: scenario.analysis_settings } : {}),
  };
  const localPrefs = JSON.parse(JSON.stringify(prefsDoc));
  if (scenario.target_overrides) localPrefs.target_overrides = scenario.target_overrides;
  if (scenario.resonance_unit) localPrefs.display.resonance_unit = scenario.resonance_unit;
  if (scenario.layout) localPrefs.layout = scenario.layout;
  const faults = { ...(scenario.faults || {}) };
  const held = [];
  window.structuredClone = structuredClone;
  // jsdom has no matchMedia, so Settings lays out for a desktop unless a scenario is a phone.
  if (scenario.phone) window.matchMedia = () => ({ matches: true, addEventListener() {} });
  window.eval(bundle);
  const configUpdates = [];
  const deviceLog = {
    usageRequests: [],
    removedPackages: [],
    removedSpeakerModels: 0,
    removedFiles: [],
    imported: [],
    undone: [],
    preferenceReads: 0,
    preferencePatches: [],
    referenceCalls: [],
  };
  window.fixture.installApplication(
    stubApplication(window, scenario, {
      configDoc,
      localPrefs,
      deviceLog,
      configUpdates,
      faults,
      held,
    })
  );
  let device = null;
  let openStore = null;
  if (scenario.device) {
    device = fakeDevice(window, scenario.device, deviceLog, (unit) => {
      const was = localPrefs.display.resonance_unit;
      localPrefs.display = { ...localPrefs.display, resonance_unit: unit };
      return was;
    });
    device.packages.owner = device;
    if (scenario.device.opens_late) {
      const opening = new Promise((resolve) => {
        openStore = () => resolve(device);
      });
      window.fixture.installDevice(opening);
    } else {
      window.fixture.installDevice(device);
    }
  }
  const doc = window.document;
  window.location.hash = 'settings';
  await waitFor(() => doc.querySelector('.va-settings:not([hidden])'));
  await settle(16);
  const snaps = {};
  for (const step of scenario.steps || []) {
    await runStep(window, step, faults, held);
    if (step.snap) {
      snaps[step.snap] = {
        ...snapshotSettings(doc),
        preferencePatches: JSON.parse(JSON.stringify(deviceLog.preferencePatches)),
      };
    }
  }
  const deviceResult = !device
    ? null
    : openStore
      ? await importBeforeStoreOpens(window, openStore, deviceLog)
      : await driveDevice(window, scenario, device, deviceLog);
  const referenceResult = scenario.drive_references
    ? await driveReferences(window, deviceLog)
    : null;
  const select = control(doc, 'Whisper backend');
  return {
    ...snapshotSettings(doc),
    snaps,
    focused: doc.activeElement.getAttribute('data-focus'),
    goalProfile: configDoc.goal_profile,
    goalProfileChosen: configDoc.goal_profile_chosen,
    sibilantOptions: Array.from(control(doc, 'Sibilant analysis').options).map((o) => o.value),
    device: deviceResult,
    references: referenceResult,
    deviceLog,
    browserSectionsHidden: Array.from(doc.querySelectorAll('[data-browser-settings]')).every(
      (node) => node.hidden
    ),
    nativeSectionsHidden: Array.from(doc.querySelectorAll('[data-native-settings]')).every(
      (node) => node.hidden
    ),
    guideLinks: Array.from(doc.querySelectorAll('a[target="_blank"]'))
      .filter((node) => node.querySelector('.va-section') && !node.closest('[hidden]'))
      .map((node) => [node.querySelector('.va-section').textContent, node.getAttribute('href')]),
    index: Array.from(doc.querySelectorAll('nav[aria-label="Settings sections"] li'))
      .filter((item) => !item.hidden)
      .map((item) => item.querySelector('button, .va-section').textContent),
    trailingLinks: Array.from(
      doc.querySelectorAll('.va-settings__sections > .va-settings__links li')
    )
      .filter((item) => !item.hidden)
      .map((item) => item.querySelector('.va-section').textContent),
    configUpdates,
    storedPreferences: localPrefs,
    value: select.value,
    options: Array.from(select.options).map((o) => ({
      value: o.value,
      disabled: o.disabled,
      selected: o.selected,
      text: o.textContent,
    })),
  };
}

(async () => {
  const { pathToFileURL } = require('url');
  const moduleEntry = path.join(root, 'tests/web_golden/module-entry.mjs');
  const { bundleModule } = await import(pathToFileURL(moduleEntry).href);
  bundle = (
    await bundleModule(
      {
        contents: `
    export {settings} from ${JSON.stringify(settingsPath)};
    export {installApplication, installDevice} from ${JSON.stringify(bootstrapPath)};
    export {prefs} from ${JSON.stringify(path.join(root, 'web/app/prefs.ts'))};
    export {PackageInUseError}
      from ${JSON.stringify(path.join(root, 'web/app/packages/errors.ts'))};
    export {theme} from ${JSON.stringify(path.join(root, 'web/app/theme.ts'))};
    export {ApplicationError}
      from ${JSON.stringify(path.join(root, 'web/app/application/contracts.ts'))};
  `,
      },
      'fixture'
    )
  ).toString();
  const out = {};
  for (const name of Object.keys(scenarios)) {
    out[name] = await render(scenarios[name]).catch((e) => {
      throw new Error(`scenario ${name}: ${e.stack}`);
    });
  }
  process.stdout.write(JSON.stringify(out));
})().catch((e) => {
  process.stderr.write((e && e.stack) || String(e));
  process.exit(1);
});
