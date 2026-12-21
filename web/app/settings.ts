import * as L from './settings-logic';
import { el } from './shared/dom-helpers';
import { prefs } from './prefs';
import { application } from './application/bootstrap';
import { loadAuthStatus } from './settings-access-key';
import { showReferences } from './settings-references';
import { deviceState, loadDevice } from './settings-device';
import { optionLabel, populateOptions, settingRow } from './settings-row';
import {
  populateBackendOptions,
  showBackendWarning,
  transcriptionGroup,
} from './settings-whisper-backend';
import { ApplicationError, type Contracts } from './application/contracts';
import {
  analysisDefaults,
  FORMANT_MODES,
  SIBILANT_METHODS,
  type AnalysisDefaults,
} from './settings-analysis-defaults';
import { showProfileSection } from './settings-profile';
import { displayState, loadDisplay } from './settings-display';
import { loadedValue, saveChange } from './settings-save';
import * as S from './settings-summaries';
import { chip } from './components/chip';
import { numberField } from './components/field';
import { select } from './components/select';
import { notice } from './components/notice';
import { placeSheetNotice } from './components/sheet';
import { saveStatus, type SaveStatus } from './components/save-status';
import { focusRenderedRoute, parseRoute } from './studio/routes';
import { layoutResetSummary } from './settings-layout-reset';
import { buildSettingsShell } from './settings-shell';
import { buildReadingPassage } from './settings-reading-passage';

const view = document.getElementById('settings-view')!;
interface SettingsControls extends ReturnType<typeof buildSettingsShell> {
  readingPassage: ReturnType<typeof buildReadingPassage>;
  whisperModelSelect: HTMLSelectElement;
  whisperBackendSelect: HTMLSelectElement;
  backendWarning: HTMLParagraphElement;
  pitchFloorInput: HTMLInputElement;
  pitchCeilingInput: HTMLInputElement;
  formantModeSelect: HTMLSelectElement;
  sibilantMethodSelect: HTMLSelectElement;
}
interface SettingsState {
  built: boolean;
  environment: 'http' | 'browser';
  whisperModel: string;
  whisperBackend: string;
  supportedWhisperModels: string[];
  supportedWhisperBackends: string[];
  capabilities: Contracts['AppConfig']['capabilities'] | null;
  analysis: AnalysisDefaults;
  /** Whether the server asks for an access key; null until /auth answers. */
  authRequired: boolean | null;
}

const PROFILE_FALLBACK = 'custom_tracking_only';
const WHISPER_MODEL_FALLBACK = 'small';
const WHISPER_BACKEND_FALLBACK = 'auto';

// ── state ──────────────────────────────────────────────────────────────────
const state: SettingsState = {
  built: false,
  environment: 'browser',
  whisperModel: WHISPER_MODEL_FALLBACK,
  whisperBackend: WHISPER_BACKEND_FALLBACK,
  supportedWhisperModels: [WHISPER_MODEL_FALLBACK],
  supportedWhisperBackends: [WHISPER_BACKEND_FALLBACK],
  // Per-host optional-feature report from GET /config. null when the server
  // omits it (an old build) — treated as all-available so the selector is
  // never bricked. Consumed to disable/annotate unavailable backend options
  // and to warn when the saved backend itself is unavailable.
  capabilities: null,
  analysis: analysisDefaults({}),
  authRequired: null,
};
const ui = {} as SettingsControls;
// The save status beside each control (SETTINGS.md "Save model").
const status = {
  whisperModel: saveStatus(),
  whisperBackend: saveStatus(),
  pitchRange: saveStatus(),
  formantMode: saveStatus(),
  sibilant: saveStatus(),
};

// Shows `next` at once and saves it; a failed save puts back the value the stores hold.
function saveSetting<T>(
  saving: SaveStatus,
  read: () => T,
  write: (value: T) => void,
  next: T,
  persist: (value: T) => Promise<unknown>,
  stillInEffect: (value: T) => string
) {
  return saveChange(saving, {
    value: next,
    read,
    show(value) {
      write(value);
      syncControls();
    },
    save: () => persist(next),
    inEffect: stillInEffect,
  });
}

function saveAnalysis<K extends keyof AnalysisDefaults>(
  saving: SaveStatus,
  key: K,
  value: AnalysisDefaults[K],
  said: (value: AnalysisDefaults[K]) => string
) {
  void saveSetting(
    saving,
    () => state.analysis[key],
    (v) => {
      state.analysis[key] = v;
    },
    value,
    (v) => application.updateConfig({ [key]: v }),
    (v) => 'Still ' + said(v) + '.'
  );
}

// ── build (static skeleton; data fills in via load) ─────────────────────────
// A Select for an analysis default, saved on change.
function analysisSelect<K extends 'formant_mode' | 'sibilant_method'>(
  label: string,
  key: K,
  options: { value: AnalysisDefaults[K]; label: string }[],
  saving: SaveStatus
) {
  return select({
    label,
    options,
    value: state.analysis[key],
    onChange: (value) => saveAnalysis(saving, key, value, optionLabel(options)),
  });
}

function pitchField(label: string, key: 'pitch_floor' | 'pitch_ceiling') {
  return numberField({
    label,
    unit: 'Hz',
    value: state.analysis[key],
    step: 1,
    validate: (value) => {
      const range = { ...typedPitchRange(), [key]: value };
      const error = L.pitchRangeError(range.pitch_floor, range.pitch_ceiling);
      return (
        error &&
        error +
          ' Not saved: still ' +
          state.analysis.pitch_floor +
          '–' +
          state.analysis.pitch_ceiling +
          ' Hz.'
      );
    },
    onSave: (value) => savePitchRange({ ...typedPitchRange(), [key]: value }),
  });
}

function build() {
  while (view.firstChild) view.removeChild(view.firstChild);

  const transcription = transcriptionGroup({
    model: status.whisperModel.root,
    onModel: (model) => {
      void saveSetting(
        status.whisperModel,
        () => state.whisperModel,
        (m) => {
          state.whisperModel = m;
        },
        model,
        (m) => application.updateConfig({ whisper_model: m }),
        (m) => 'Still ' + m + '.'
      );
    },
    backend: status.whisperBackend.root,
    onBackend: (backend) => {
      void saveSetting(
        status.whisperBackend,
        () => state.whisperBackend,
        (b) => {
          state.whisperBackend = b;
        },
        backend,
        (b) => application.updateConfig({ whisper_backend: b }),
        (b) => 'Still ' + L.whisperOptionLabel(b) + '.'
      );
    },
  });
  ui.whisperModelSelect = transcription.model;
  ui.whisperBackendSelect = transcription.backend;
  ui.backendWarning = transcription.warning;
  const floor = pitchField('Pitch floor', 'pitch_floor');
  const ceiling = pitchField('Pitch ceiling', 'pitch_ceiling');
  ui.pitchFloorInput = floor.querySelector('input')!;
  ui.pitchCeilingInput = ceiling.querySelector('input')!;
  const formantMode = analysisSelect(
    'Formant mode',
    'formant_mode',
    FORMANT_MODES,
    status.formantMode
  );
  const sibilant = analysisSelect(
    'Sibilant analysis',
    'sibilant_method',
    SIBILANT_METHODS,
    status.sibilant
  );
  ui.formantModeSelect = formantMode.control;
  ui.sibilantMethodSelect = sibilant.control;
  ui.readingPassage = buildReadingPassage(refreshSummaries);

  Object.assign(
    ui,
    buildSettingsShell(
      view,
      [
        el('p', {
          class: 'va-caption',
          text:
            'Used for new analyses. Earlier results keep the settings they were analyzed with. ' +
            'Most voices need no change.',
        }),
        settingRow(
          'Pitch range',
          'Where the analyzer looks for your pitch. Lower the floor if creaky low notes are missed; ' +
            'raise the ceiling if your highest pitch is cut off.',
          el('div', {
            class: 'va-band-fields',
            children: [floor, el('span', { class: 'va-band-fields__to', text: 'to' }), ceiling],
          }),
          status.pitchRange.root
        ),
        settingRow(
          null,
          'Whole recording measures the formants across all voiced sound. Both also measures each vowel.',
          formantMode.root,
          status.formantMode.root
        ),
        settingRow(
          null,
          'Energy heuristic finds /s/ and /z/ by their high-frequency energy. Word-gated looks only inside ' +
            'transcribed words and needs transcription. Off skips it, which suits noisy or compressed recordings.',
          sibilant.root,
          status.sibilant.root
        ),
        ui.readingPassage.root,
        transcription.root,
      ],
      refreshSummaries,
      () => prefs.reload().then(activate)
    )
  );
  state.built = true;
}

function refreshSummaries() {
  if (!state.built) return;
  const { rows } = ui;
  const display = displayState();
  const online = navigator.onLine;
  const shown = deviceState();
  const labels = {
    formant_mode: optionLabel(FORMANT_MODES)(state.analysis.formant_mode),
    sibilant_method: optionLabel(SIBILANT_METHODS)(state.analysis.sibilant_method),
  };
  rows.display.setSummary(S.displaySummary(display.resonanceUnit));
  const analysis = S.analysisSummary(state.analysis, analysisDefaults({}), (key) => labels[key]);
  rows.analysis.setSummary(
    ui.readingPassage.isCustom() ? `${analysis} Reading passage Custom.` : analysis
  );
  rows.storage.setSummary(S.storageSummary(shown.usage, shown.unindexed));
  rows.runtime.setSummary('Included with the app. Works offline.');
  rows.remote.setSummary(S.remoteSummary(!!ui.authKeyInput.value.trim(), state.authRequired));
  rows.layout.setSummary(layoutResetSummary());
  ui.layout.showOnline(online);
}

const range = (a: AnalysisDefaults) => ({
  pitch_floor: a.pitch_floor,
  pitch_ceiling: a.pitch_ceiling,
});

// ── interactions ────────────────────────────────────────────────────────────
// The pitch range as typed, for the field being validated or saved to pair with the other one.
function typedPitchRange() {
  return {
    pitch_floor: parseFloat(ui.pitchFloorInput.value),
    pitch_ceiling: parseFloat(ui.pitchCeilingInput.value),
  };
}

// Saves a range both fields accept; a field that does not says why under it (pitchField).
function savePitchRange(next: { pitch_floor: number; pitch_ceiling: number }) {
  void saveSetting(
    status.pitchRange,
    () => range(state.analysis),
    (r) => {
      Object.assign(state.analysis, r);
    },
    next,
    (r) => application.updateConfig(r),
    (r) => 'Still ' + r.pitch_floor + '–' + r.pitch_ceiling + ' Hz.'
  );
}

// ── sync controls to state ──────────────────────────────────────────────────
function syncControls() {
  if (ui.whisperModelSelect.value !== state.whisperModel)
    ui.whisperModelSelect.value = state.whisperModel;
  if (ui.whisperBackendSelect.value !== state.whisperBackend)
    ui.whisperBackendSelect.value = state.whisperBackend;
  syncNumber(ui.pitchFloorInput, state.analysis.pitch_floor);
  syncNumber(ui.pitchCeilingInput, state.analysis.pitch_ceiling);
  if (ui.formantModeSelect.value !== state.analysis.formant_mode)
    ui.formantModeSelect.value = state.analysis.formant_mode;
  if (ui.sibilantMethodSelect.value !== state.analysis.sibilant_method)
    ui.sibilantMethodSelect.value = state.analysis.sibilant_method;
  refreshSummaries();
  showBackendWarning(
    ui.backendWarning,
    state.environment === 'http',
    state.capabilities,
    state.whisperBackend
  );
}

// Leaves an entry the user is still correcting (such as an empty field) as typed.
function syncNumber(input: HTMLInputElement, value: number) {
  if (Number.isFinite(value) && parseFloat(input.value) !== value) input.value = String(value);
}

// ── load + activation ───────────────────────────────────────────────────────
// A page that could not read the saved settings shows none of them, so no control can save a
// fallback value over them.
let loadError: HTMLElement | null = null;
function showLoadFailure(failed: boolean, error?: unknown) {
  ui.body.hidden = failed;
  loadError?.remove();
  loadError = failed
    ? notice({
        kind: 'error',
        title: 'Settings load failed',
        caption:
          "Your saved settings couldn't be read, so they can't be changed until they load." +
          (error instanceof ApplicationError ? ' Error code ' + error.code : ''),
        actions: [
          {
            label: 'Try again',
            onPress: () => {
              void activate();
            },
          },
        ],
      })
    : null;
  if (loadError) {
    ui.loadNotice.append(loadError);
    placeSheetNotice(loadError);
  }
}

// A load that a newer one has replaced draws nothing, so the newer stored values win.
let latestLoad = 0;

async function load(call: number) {
  const prefsState = prefs.get();
  return Promise.all([
    application.getConfig(),
    application.getProfiles(),
    prefsState ? Promise.resolve(prefsState) : prefs.load(),
    application.getCapabilities(),
    application.listSessions().catch((error: unknown) => {
      console.warn('Settings could not read the last recording for the band editors.', error);
      return null;
    }),
  ]).then(function ([cfg, prof, pr, capabilities, sessions]) {
    if (call !== latestLoad) return;
    state.environment = capabilities.environment;
    ui.buildChip.replaceChildren(
      chip({ text: state.environment === 'http' ? 'Local server' : 'Browser version' })
    );
    view.querySelectorAll<HTMLElement>('[data-native-settings]').forEach((section) => {
      section.hidden = state.environment !== 'http';
    });
    view.querySelectorAll<HTMLElement>('[data-browser-settings]').forEach((section) => {
      section.hidden = state.environment !== 'browser';
    });
    const deviceLoaded = state.environment === 'browser' ? loadDevice() : undefined;
    // The browser build reports speaker_similarity.references false until a control names an
    // enrolled reference for an analysis or Progress; the installed app omits it.
    showReferences(cfg.capabilities?.speaker_similarity?.references !== false);
    state.supportedWhisperModels =
      Array.isArray(cfg.supported_models) && cfg.supported_models.length
        ? cfg.supported_models
        : [WHISPER_MODEL_FALLBACK];
    state.supportedWhisperBackends =
      Array.isArray(cfg.supported_backends) && cfg.supported_backends.length
        ? cfg.supported_backends
        : [WHISPER_BACKEND_FALLBACK];
    // A control whose save is in flight keeps showing that save's value.
    const model = cfg.whisper_model || state.supportedWhisperModels[0] || WHISPER_MODEL_FALLBACK;
    if (loadedValue(status.whisperModel, model)) state.whisperModel = model;
    const backend = cfg.whisper_backend || WHISPER_BACKEND_FALLBACK;
    if (loadedValue(status.whisperBackend, backend)) state.whisperBackend = backend;
    const analysis = analysisDefaults(cfg.analysis_settings || {});
    if (loadedValue(status.pitchRange, range(analysis)))
      Object.assign(state.analysis, range(analysis));
    if (loadedValue(status.formantMode, analysis.formant_mode))
      state.analysis.formant_mode = analysis.formant_mode;
    if (loadedValue(status.sibilant, analysis.sibilant_method))
      state.analysis.sibilant_method = analysis.sibilant_method;
    // A server that predates the capabilities field leaves this null, which
    // backendAvailability reads as all-available (never brick the selector).
    // A PRESENT-but-malformed report gets the same all-available treatment,
    // but unlike the old-server case it is a server schema regression —
    // leave a breadcrumb instead of letting the gating no-op untraceably.
    if (L.capabilitiesMalformed(cfg.capabilities)) {
      console.warn(
        'Settings: /config capabilities is malformed; treating every backend as available.'
      );
    }
    state.capabilities = cfg.capabilities || null;
    loadDisplay(pr);
    ui.readingPassage.load(pr.reading_passage);
    populateOptions(ui.whisperModelSelect, state.supportedWhisperModels);
    // Word-gated needs transcription: the browser build has none, and an installed app
    // may lack every Whisper backend. A saved Word-gated default stays selectable.
    const canGate =
      state.environment === 'http' &&
      (L.backendAvailability(state.capabilities, 'auto').available ||
        state.analysis.sibilant_method === 'word_gated');
    populateOptions(
      ui.sibilantMethodSelect,
      SIBILANT_METHODS.filter(function (m) {
        return m.value !== 'word_gated' || canGate;
      }).map(function (m) {
        return m.value;
      }),
      optionLabel(SIBILANT_METHODS)
    );
    populateBackendOptions(
      ui.whisperBackendSelect,
      state.supportedWhisperBackends,
      state.capabilities,
      state.whisperBackend
    );
    syncControls();
    if (state.environment === 'http') {
      loadAuthStatus(ui.authKeyInput, ui.authStatus)
        .then((required) => {
          if (call !== latestLoad) return;
          state.authRequired = required;
          refreshSummaries();
        })
        .catch((error: unknown) => window.reportError(error));
    }
    showProfileSection(
      {
        profiles: prof.profiles || [],
        profileKey: cfg.goal_profile || PROFILE_FALLBACK,
        chosen: cfg.goal_profile_chosen,
        overrides: pr.target_overrides || {},
        resonanceUnit: displayState().resonanceUnit,
      },
      sessions
    );
    return deviceLoaded;
  });
}

async function activate() {
  if (!state.built) build();
  const call = ++latestLoad;
  ui.main.hidden = true;
  ui.main.before(ui.outline);
  try {
    await load(call);
    if (call === latestLoad) showLoadFailure(false);
  } catch (err) {
    console.warn('Settings load failed', err);
    if (call === latestLoad) showLoadFailure(true, err);
  } finally {
    if (call === latestLoad) {
      ui.outline.remove();
      ui.main.hidden = false;
      focusRenderedRoute('settings');
    }
  }
}
function isActive() {
  return parseRoute().route === 'settings';
}
window.addEventListener('hashchange', function () {
  if (isActive()) void activate();
});
if (isActive()) void activate();

export const settings = { activate };
