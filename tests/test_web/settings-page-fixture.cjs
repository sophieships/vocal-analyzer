// The stub application the Settings DOM harness (settings-harness.cjs) installs, with its
// profiles, preferences and the server's preferences merge, and readers for what the page shows:
// the head, the save statuses, the profile, the band editors and the other sections' controls.
const { settle, waitFor } = require('./settings-device-fixture.cjs');

const profilesDoc = {
  profiles: [
    {
      key: 'feminine_reference',
      display_name: 'Feminine reference',
      target_bands: {
        pitch: { low: 165, high: 255 },
        resonance: { low: 1175, high: 1300 },
        expressiveness: { low: 3, high: 6 },
      },
      target_labels: { pitch: 'feminine', resonance: 'feminine', expressiveness: 'feminine' },
    },
    {
      key: 'masculine_reference',
      display_name: 'Masculine reference',
      target_bands: {
        pitch: { low: 90, high: 155 },
        resonance: { low: 990, high: 1100 },
        expressiveness: { low: 3, high: 6 },
      },
      target_labels: { pitch: 'masculine', resonance: 'masculine', expressiveness: 'masculine' },
    },
    {
      key: 'custom_tracking_only',
      display_name: 'Tracking only',
      target_bands: {},
      target_labels: {},
    },
  ],
  default_profile: 'feminine_reference',
};
const prefsDoc = {
  target_overrides: {},
  display: { resonance_unit: 'dispersion_hz', default_timeline_zoom: 'phrase' },
};

// Enrolls "alto" through the form, then deletes the first listed reference: reads the list,
// the undo bar and the calls while the bar is up and after Undo, then deletes it again and
// leaves Settings, which sends the delete.
async function driveReferences(window, log) {
  const doc = window.document;
  const names = () =>
    Array.from(doc.querySelectorAll('#reference-list li')).map(
      (row) => row.querySelector('.va-setting__label').textContent
    );
  const status = () => doc.getElementById('reference-status').textContent;
  const bar = doc.querySelector('.va-undo');
  const barText = () =>
    bar && !bar.hidden ? bar.querySelector('.va-undo__text').textContent : null;
  const shown = () => ({
    names: names(),
    undoBar: barText(),
    calls: log.referenceCalls.map((call) => call.join(' ')),
  });
  const out = { listed: names(), listedStatus: status() };
  doc.querySelector('input[aria-label="Reference name"]').value = 'alto';
  const file = doc.querySelector('input[aria-label="Reference audio"]');
  const choose = Array.from(doc.querySelectorAll('button')).find(
    (b) => b.textContent === 'Choose audio file'
  );
  const chosenName = () => doc.getElementById(choose.getAttribute('aria-describedby')).textContent;
  let pickerOpened = 0;
  file.click = () => {
    pickerOpened += 1;
  };
  out.beforeChoice = { pickerOpened, chosenName: chosenName() };
  choose.click();
  Object.defineProperty(file, 'files', {
    configurable: true,
    value: [new window.File(['RIFF'], 'alto.wav', { type: 'audio/wav' })],
  });
  file.dispatchEvent(new window.Event('change', { bubbles: true }));
  out.afterChoice = {
    pickerOpened,
    chosenName: chosenName(),
    nameBesideButton: choose.nextElementSibling.textContent,
  };
  Array.from(doc.querySelectorAll('button'))
    .find((b) => b.textContent === 'Enroll')
    .click();
  await waitFor(() => status() === 'Reference enrolled.');
  out.enrolled = { names: names(), status: status() };
  doc.querySelector('#reference-list li button').click();
  await settle();
  out.pending = shown();
  const undo = Array.from(bar.querySelectorAll('button')).find((b) => b.textContent === 'Undo');
  if (!bar.hidden) undo.click();
  await settle();
  out.undone = shown();
  doc.querySelector('#reference-list li button').click();
  await settle();
  window.location.hash = 'progress';
  await waitFor(() => status() === 'Reference deleted.');
  out.deleted = { names: names(), status: status() };
  out.calls = log.referenceCalls.map((call) => call.join(' '));
  return out;
}

// Applies a preferences patch the way the server does: display and each page's surface_display
// merge per field, and target overrides per metric with null clearing one; other sections are replaced.
function mergePreferences(stored, patch) {
  const { display, target_overrides: overrides, surface_display: surfaces, ...rest } = patch;
  Object.assign(stored, rest);
  if (display) stored.display = { ...stored.display, ...display };
  for (const [surface, fields] of Object.entries(surfaces || {})) {
    stored.surface_display = {
      ...stored.surface_display,
      [surface]: { ...stored.surface_display?.[surface], ...fields },
    };
  }
  if (overrides) {
    const next = { ...stored.target_overrides };
    for (const [metric, band] of Object.entries(overrides)) {
      if (band === null) delete next[metric];
      else next[metric] = band;
    }
    stored.target_overrides = next;
  }
}

// The control named `name` by its aria-label (a band handle) or its <label> (a Select, a Field);
// `byLabel` looks at the <label> first, for a field that shares its name with a band handle.
function labeled(doc, name, byLabel = false) {
  const label = Array.from(doc.querySelectorAll('label')).find((item) => item.textContent === name);
  const node = doc.querySelector(`[aria-label="${name}"]`);
  if (label && (byLabel || !node)) return doc.getElementById(label.getAttribute('for'));
  if (!node) throw new Error(`no control named ${name}`);
  return node;
}

// The pressed segment of the Segmented control named `group` ("Resonance unit").
const pressed = (doc, group) =>
  doc.querySelector(`.va-seg[aria-label="${group}"] [aria-pressed="true"]`).textContent;
const shownDisplay = (doc) => ({
  resonance_unit: pressed(doc, 'Resonance unit'),
  default_timeline_zoom: pressed(doc, 'Timeline opens at'),
  appearance: pressed(doc, 'Appearance'),
});

const textOf = (node) => (node && !node.hidden ? node.textContent : null);

// Each save status by what it sits beside: a band editor's metric, "profile", or the row's label.
function saveStatuses(doc) {
  const out = {};
  for (const node of doc.querySelectorAll('.va-save')) {
    const editor = node.closest('.va-band-editor');
    const owner = editor
      ? editor.getAttribute('data-metric')
      : node.closest('.va-settings-profile')
        ? 'profile'
        : node.closest('.va-setting').querySelector('.va-setting__label, .va-field__label')
            .textContent;
    const effect = node.querySelector('.va-save__effect');
    out[owner] = {
      state: node.getAttribute('data-state') || 'idle',
      text: Array.from(node.children)
        .filter((child) => child !== effect && child.getAttribute('aria-hidden') !== 'true')
        .map((child) => child.textContent)
        .filter(Boolean)
        .join(' · '),
      inEffect: effect ? effect.textContent : null,
    };
  }
  return out;
}

function bandEditors(doc) {
  const out = {};
  for (const editor of doc.querySelectorAll('.va-band-editor')) {
    const reset = editor.querySelector('[data-focus$="-reset"]');
    out[editor.getAttribute('data-metric')] = {
      name: editor.querySelector('h3').textContent,
      handles: Array.from(editor.querySelectorAll('[role="slider"]'), (h) =>
        h.getAttribute('aria-valuetext')
      ),
      fields: Array.from(editor.querySelectorAll('input'), (input) => input.value),
      fieldError: textOf(
        Array.from(editor.querySelectorAll('.va-field__message')).find((m) => !m.hidden) || null
      ),
      caption: editor.querySelector('.va-caption').textContent,
      last: textOf(editor.querySelector('.va-band-editor__last')),
      note: textOf(editor.querySelector('.va-band-editor__note')),
      profileOutline: !!editor.querySelector('.va-band-editor__ref'),
      reset: reset ? reset.textContent : null,
    };
  }
  return out;
}

// Whether the Whisper Selects show, and the sentence above them.
function transcription(doc) {
  const controls = labeled(doc, 'Whisper backend').closest('.va-settings__group');
  return {
    whisperControlsShown: !controls.hidden,
    backendWarning: textOf(controls.previousElementSibling),
  };
}

// What Settings shows, read the way the person sees it.
function snapshotSettings(doc) {
  const radios = Array.from(doc.querySelectorAll('.va-settings-profile [role="radio"]'));
  const bands = doc.querySelector('.va-settings-profile__bands');
  const pitchError =
    Array.from(
      labeled(doc, 'Pitch floor').closest('.va-setting').querySelectorAll('.va-field__message')
    ).find((message) => !message.hidden) || null;
  const undo = doc.querySelector('.va-undo');
  return {
    loadingShown: !!doc.querySelector('.va-skeleton'),
    theme: {
      stored: doc.defaultView.localStorage.getItem('va-theme'),
      shown: doc.documentElement.getAttribute('data-theme'),
    },
    mainHidden: doc.querySelector('main.va-settings').hidden,
    head: {
      title: textOf(doc.querySelector('h1')),
      build: textOf(doc.querySelector('.va-settings__title .va-chip')),
    },
    loadNotice: doc.querySelector('.va-notice')
      ? doc.querySelector('.va-notice').textContent
      : null,
    bodyHidden: doc.querySelector('.va-settings > div[hidden]') !== null,
    saves: saveStatuses(doc),
    profile: {
      options: radios.map((r) => r.querySelector('.va-radio__label').textContent),
      checked: radios
        .filter((r) => r.getAttribute('aria-checked') === 'true')
        .map((r) => r.querySelector('.va-radio__label').textContent),
    },
    editors: bandEditors(doc),
    trackingOnly: doc.querySelector('.va-band-editor')
      ? null
      : {
          body: textOf(bands.querySelector('p.va-body')),
          rails: Array.from(bands.querySelectorAll('.va-band-scale'), (scale) => scale.textContent),
        },
    undoBar: undo && !undo.hidden ? undo.querySelector('.va-undo__text').textContent : null,
    referencesShown: !doc.getElementById('reference-form').closest('.va-settings__group').hidden,
    enrollShown: !doc.getElementById('reference-form').closest('.va-setting').hidden,
    analysis: Object.fromEntries(
      ['Pitch floor', 'Pitch ceiling', 'Formant mode', 'Sibilant analysis'].map((label) => [
        label,
        labeled(doc, label).value,
      ])
    ),
    pitchError: textOf(pitchError),
    pitchHelp: textOf(
      labeled(doc, 'Pitch floor')
        .closest('.va-setting')
        .querySelector('.va-setting__text .va-caption')
    ),
    ...transcription(doc),
    display: shownDisplay(doc),
    sections: Array.from(doc.querySelectorAll('.va-summary'))
      .filter((node) => !node.hidden)
      .map((node) => {
        const toggle = node.querySelector('.va-summary__toggle');
        return {
          title: node.querySelector('.va-section').textContent,
          heading: toggle ? 'row' : 'plain',
          expanded: toggle ? toggle.getAttribute('aria-expanded') : null,
          bodyHidden: node.querySelector('.va-summary__body').hidden,
        };
      }),
    summaries: Object.fromEntries(
      Array.from(doc.querySelectorAll('.va-summary__line')).map((line) => [
        line.parentElement.querySelector('.va-section').textContent,
        line.textContent,
      ])
    ),
    saveButtons: Array.from(doc.querySelectorAll('button')).filter((b) =>
      /Save changes|Use this profile|Reset to defaults/.test(b.textContent)
    ).length,
  };
}

// The application Settings talks to, backed by configDoc, localPrefs, deviceLog and
// configUpdates (which the harness reads back), failing where the scenario asks.
// `faults` names the writes that fail right now (config, prefs), `slow_config_ms` delays each
// config write, which then fails or not as `config` said when it was sent, `hold_config` keeps
// each config write unanswered until a step releases it (pushing its release onto `held`), and
// `slow_first_prefs_patch_ms` delays the first preferences write; a step can change them.
function stubApplication(
  window,
  scenario,
  { configDoc, localPrefs, deviceLog, configUpdates, faults, held }
) {
  let configReads = 0;
  let capabilityReads = 0;
  let references = (scenario.references || []).map((name) => ({ name }));
  return {
    getConfig: () => {
      if (++configReads === 1 && scenario.throw_first_config) throw new Error('config read failed');
      return Promise.resolve(configDoc);
    },
    listSessions: async () => {
      if (faults.hold_sessions) await new Promise((resolve) => held.push(resolve));
      return {
        items: scenario.last
          ? [{ id: 'last', timestamp: '2025-10-15T12:00:00Z', headlines: scenario.last }]
          : [],
        near_margins: { pitch: 1.0, resonance: 0.5, expressiveness: 0.5 },
      };
    },
    updateConfig: async (update) => {
      configUpdates.push(update);
      // The browser application refuses the native Whisper fields.
      const whisper = 'whisper_model' in update || 'whisper_backend' in update;
      if (scenario.environment === 'browser' && whisper) {
        throw new Error('Native transcription settings is unavailable in this browser.');
      }
      const fails = faults.config;
      if (faults.slow_config_ms)
        await new Promise((resolve) => setTimeout(resolve, faults.slow_config_ms));
      if (faults.hold_config) await new Promise((resolve) => held.push(resolve));
      if (fails) {
        throw new Error('config write failed');
      }
      if ('goal_profile' in update) configDoc.goal_profile_chosen = true;
      return Object.assign(configDoc, update);
    },
    getProfiles: async () => profilesDoc,
    getCapabilities: async () => {
      capabilityReads++;
      if (scenario.slow_capabilities_ms)
        await new Promise((resolve) => setTimeout(resolve, scenario.slow_capabilities_ms));
      if (scenario.fail_first_capabilities && capabilityReads === 1) {
        throw new window.fixture.ApplicationError('NETWORK_ERROR', 'Capabilities request failed');
      }
      return { environment: scenario.environment || 'http' };
    },
    getPreferences: async () => {
      deviceLog.preferenceReads++;
      if (scenario.device && scenario.device.prefs_read_fails && deviceLog.imported.length) {
        throw new window.Error('preferences are locked');
      }
      return JSON.parse(JSON.stringify(localPrefs));
    },
    patchPreferences: async (body) => {
      deviceLog.preferencePatches.push(body);
      // The first preferences write is answered late.
      if (faults.slow_first_prefs_patch_ms && deviceLog.preferencePatches.length === 1) {
        await new Promise((resolve) => setTimeout(resolve, faults.slow_first_prefs_patch_ms));
      }
      if (faults.prefs) {
        throw new Error('prefs patch rejected');
      }
      // Another tab saved after this page read the preferences, so this write is refused.
      if (scenario.newer_preferences && deviceLog.preferencePatches.length === 1) {
        mergePreferences(localPrefs, scenario.newer_preferences);
        throw new window.fixture.ApplicationError(
          'PREFERENCES_CONFLICT',
          'Preferences changed in another tab.',
          409
        );
      }
      mergePreferences(localPrefs, body);
      return JSON.parse(JSON.stringify(localPrefs));
    },
    authStatus: async () => {
      if (faults.auth_status) throw new Error('Access-key status request refused');
      return { required: false };
    },
    listReferences: async () => {
      deviceLog.referenceCalls.push(['list']);
      return { references };
    },
    createReference: async (name, file) => {
      deviceLog.referenceCalls.push(['create', name, file.name]);
      references = [...references, { name }];
      return { name };
    },
    deleteReference: async (name) => {
      deviceLog.referenceCalls.push(['delete', name]);
      references = references.filter((r) => r.name !== name);
    },
  };
}

module.exports = {
  labeled,
  profilesDoc,
  prefsDoc,
  stubApplication,
  driveReferences,
  mergePreferences,
  shownDisplay,
  snapshotSettings,
};
