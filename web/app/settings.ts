import * as L from './settings-logic';
import { el } from './shared/dom-helpers';
import { prefs, type Preferences } from './prefs';
import { genderPrefs } from './gender-prefs';
import { application } from './application/bootstrap';
import { accessKeyRow, loadAuthStatus } from './settings-access-key';
import { buildReferencesSection, refreshReferences } from './settings-references';
import { buildDeviceSections, deviceState, loadDevice } from './settings-device';
import { buildReminderSection } from './settings-reminder';
import { buildSeg, optionLabel, populateOptions, settingRow, syncSeg, type Segment } from './settings-row';
import { populateBackendOptions, showBackendWarning, transcriptionGroup } from './settings-whisper-backend';
import type { Contracts } from './application/contracts';
import { analysisDefaults, FORMANT_MODES, SIBILANT_METHODS, type AnalysisDefaults } from './settings-analysis-defaults';
import { buildProfileSection, loadProfileSection, setProfileDisplay } from './settings-profile';
import { patchPreferences, saveChange } from './settings-save';
import * as S from './settings-summaries';
import { pageOutline } from './page-outline';
import { settingsLayout, type SettingsLayout } from './settings-index';
import { button } from './components/button';
import { chip } from './components/chip';
import { numberField } from './components/field';
import { select } from './components/select';
import { summaryRow, type SummaryRow } from './components/summary-row';
import { notice } from './components/notice';
import { saveStatus, type SaveStatus } from './components/save-status';

const view = document.getElementById('settings-view')!;
interface SettingsControls {
  gender: HTMLDivElement;
  unitSeg: Segment;
  zoomSeg: Segment;
  whisperModelSelect: HTMLSelectElement;
  whisperBackendSelect: HTMLSelectElement;
  backendWarning: HTMLParagraphElement;
  pitchFloorInput: HTMLInputElement;
  pitchCeilingInput: HTMLInputElement;
  formantModeSelect: HTMLSelectElement;
  sibilantMethodSelect: HTMLSelectElement;
  authKeyInput: HTMLInputElement;
  authStatus: HTMLParagraphElement;
  buildChip: HTMLElement;
  outline: HTMLDivElement;
  loadNotice: HTMLDivElement;
  body: HTMLDivElement;
  layout: SettingsLayout;
}
interface DisplayChoices {
  resonance_unit: 'dispersion_hz' | 'vtl_cm';
  default_timeline_zoom: 'phrase' | 'full';
}
interface SettingsState {
  built: boolean;
  environment: 'http' | 'browser';
  showClassification: boolean;
  whisperModel: string;
  whisperBackend: string;
  supportedWhisperModels: string[];
  supportedWhisperBackends: string[];
  capabilities: Contracts['AppConfig']['capabilities'] | null;
  analysis: AnalysisDefaults;
  display: DisplayChoices;
  /** Whether the server asks for an access key; null until /auth answers. */
  authRequired: boolean | null;
}

var PROFILE_FALLBACK = "custom_tracking_only";
var WHISPER_MODEL_FALLBACK = "small";
var WHISPER_BACKEND_FALLBACK = "auto";


// ── state ──────────────────────────────────────────────────────────────────
var state: SettingsState = {
  built: false,
  environment: 'browser',
  showClassification: true,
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
  display: { resonance_unit: "dispersion_hz", default_timeline_zoom: "phrase" },
  authRequired: null,
};
let ui = {} as SettingsControls;
// The More settings sections by key, each opened from its Summary row on a phone.
const rows: Record<string, SummaryRow> = {};
// The save status beside each control (SETTINGS.md "Save model").
const status = {
  gender: saveStatus(), unit: saveStatus(), zoom: saveStatus(), whisperModel: saveStatus(),
  whisperBackend: saveStatus(), pitchRange: saveStatus(), formantMode: saveStatus(), sibilant: saveStatus(),
  layouts: saveStatus(),
};

function displayChoices(pr: Preferences): DisplayChoices {
  return {
    resonance_unit: pr.display && pr.display.resonance_unit === "vtl_cm" ? "vtl_cm" : "dispersion_hz",
    default_timeline_zoom: pr.display && pr.display.default_timeline_zoom === "full" ? "full" : "phrase",
  };
}

// Shows `next` at once and saves it; a failed save puts back the value the stores hold.
function saveSetting<T>(saving: SaveStatus, read: () => T, write: (value: T) => void, next: T,
  persist: (value: T) => Promise<unknown>, stillInEffect: (value: T) => string) {
  const previous = read();
  return saveChange(saving, {
    apply() { write(next); syncControls(); },
    save: () => persist(next),
    revert() { write(previous); syncControls(); },
    inEffect: () => stillInEffect(previous),
  });
}

function saveAnalysis<K extends keyof AnalysisDefaults>(saving: SaveStatus, key: K, value: AnalysisDefaults[K], said: (value: AnalysisDefaults[K]) => string) {
  void saveSetting(saving, () => state.analysis[key], v => { state.analysis[key] = v; }, value,
    v => application.updateConfig({ [key]: v }), v => "Still " + said(v) + ".");
}

// ── build (static skeleton; data fills in via load) ─────────────────────────
// A Select for an analysis default, saved on change.
function analysisSelect<K extends 'formant_mode' | 'sibilant_method'>(label: string, key: K, options: {value: AnalysisDefaults[K]; label: string}[], saving: SaveStatus) {
  return select({ label, options, value: state.analysis[key], onChange: (value) => saveAnalysis(saving, key, value, optionLabel(options)) });
}

function pitchField(label: string, key: 'pitch_floor' | 'pitch_ceiling') {
  return numberField({ label, unit: "Hz", value: state.analysis[key], step: 1,
    validate: (value) => {
      const range = { ...typedPitchRange(), [key]: value };
      const error = L.pitchRangeError(range.pitch_floor, range.pitch_ceiling);
      return error && error + " Not saved: still " + state.analysis.pitch_floor + "–" + state.analysis.pitch_ceiling + " Hz.";
    },
    onSave: (value) => savePitchRange({ ...typedPitchRange(), [key]: value }) });
}

function build() {
  while (view.firstChild) view.removeChild(view.firstChild);

  ui.gender = el("div", { class: "switch", attrs: { role: "switch", tabindex: "0", "aria-checked": "true", "aria-label": "Gender coding" },
    on: { click: toggleGender, keydown: function (e) {
      if (e.key === " " || e.key === "Enter") { e.preventDefault(); toggleGender(); }
    } } });
  ui.unitSeg = buildSeg([
    { value: "dispersion_hz", label: "Formant dispersion (Hz)" },
    { value: "vtl_cm", label: "Vocal tract length (cm)" },
  ], function (v) {
    if (v === state.display.resonance_unit) return;
    void saveSetting(status.unit, () => state.display.resonance_unit, u => { state.display.resonance_unit = u; showBandUnits(); }, v,
      u => patchPreferences({ display: { resonance_unit: u } }), u => "Resonance still shows in " + L.resonanceUnitLabel(u) + ".");
  });
  ui.zoomSeg = buildSeg([
    { value: "phrase", label: "Phrase" },
    { value: "full", label: "Full recording" },
  ], function (v) {
    if (v === state.display.default_timeline_zoom) return;
    void saveSetting(status.zoom, () => state.display.default_timeline_zoom, z => { state.display.default_timeline_zoom = z; }, v,
      z => patchPreferences({ display: { default_timeline_zoom: z } }),
      z => "The timeline still opens at " + (z === "full" ? "the full recording" : "a phrase") + ".");
  });
  const transcription = transcriptionGroup({
    model: status.whisperModel.root, onModel: (model) => {
      void saveSetting(status.whisperModel, () => state.whisperModel, m => { state.whisperModel = m; }, model,
        m => application.updateConfig({ whisper_model: m }), m => "Still " + m + ".");
    },
    backend: status.whisperBackend.root, onBackend: (backend) => {
      void saveSetting(status.whisperBackend, () => state.whisperBackend, b => { state.whisperBackend = b; }, backend,
        b => application.updateConfig({ whisper_backend: b }), b => "Still " + L.whisperOptionLabel(b) + ".");
    },
  });
  ui.whisperModelSelect = transcription.model;
  ui.whisperBackendSelect = transcription.backend;
  ui.backendWarning = transcription.warning;
  const floor = pitchField("Pitch floor", "pitch_floor");
  const ceiling = pitchField("Pitch ceiling", "pitch_ceiling");
  ui.pitchFloorInput = floor.querySelector("input")!;
  ui.pitchCeilingInput = ceiling.querySelector("input")!;
  const formantMode = analysisSelect("Formant mode", "formant_mode", FORMANT_MODES, status.formantMode);
  const sibilant = analysisSelect("Sibilant analysis", "sibilant_method", SIBILANT_METHODS, status.sibilant);
  ui.formantModeSelect = formantMode.control;
  ui.sibilantMethodSelect = sibilant.control;

  // Hidden until the first load has filled in the targets, the environment's sections and the
  // packages, so the page lays out once and a control does not move while it is being pressed.
  // The outline stands in for it meanwhile.
  var main = el("main", { class: "va-settings", attrs: { hidden: true } });
  ui.outline = pageOutline("Loading Settings", [{ height: 120 }, { height: 320 }, { height: 72 }, { height: 72 }]);
  ui.outline.classList.add("va-settings");

  main.appendChild(el("header", { class: "va-settings__head", children: [
    el("div", { class: "va-settings__title", children: [
      el("h1", { class: "va-page", text: "Settings" }),
      ui.buildChip = el("span", {}),
    ] }),
    el("p", { class: "va-body", text: "Changes save as you make them, and confirm beside what you changed." }),
  ] }));
  ui.loadNotice = main.appendChild(el("div", {}));
  ui.body = main.appendChild(el("div", { attrs: { hidden: true } }));

  const accessKey = accessKeyRow(refreshSummaries);
  ui.authKeyInput = accessKey.input;
  ui.authStatus = accessKey.status;

  // An import can add preferences and settings. Reading them again applies them on every
  // surface and redraws this page from them.
  const device = buildDeviceSections(function () {
    return Promise.all([prefs.reload(), genderPrefs.reloadGlobal()]).then(load);
  }, refreshSummaries);

  const section = (id: string, title: string, content: Node[], build?: 'native' | 'browser') => {
    const row = summaryRow({ id: "settings-" + id, title, content });
    if (build) row.root.setAttribute("data-" + build + "-settings", "");
    rows[id] = row;
    return row;
  };
  const sections = [
    section("display", "Display", [
      settingRow("Gender coding",
        "Show the masculine / androgynous / feminine reference bands and position colouring. "
        + "Turn off to see raw values and your own target band only. Applies everywhere "
        + "immediately and clears any per-page gender-coding toggles.", ui.gender, status.gender.root),
      settingRow("Resonance unit",
        "How resonance reads across the app. Both are the same measurement; dispersion in hertz is the "
        + "default, centimetres when that's more intuitive.", ui.unitSeg, status.unit.root),
      settingRow("Default timeline zoom",
        "Where the Studio timeline opens. Phrase keeps contours legible on long recordings.", ui.zoomSeg, status.zoom.root),
    ]),
    section("analysis", "Analysis defaults", [
      el("p", { class: "va-caption", text:
        "Used by every new analysis and re-analysis from Home, Studio, and Practice. "
        + "Results you already have keep the settings they were analyzed with. Most voices need no change." }),
      settingRow("Pitch range",
        "Where the analyzer looks for your pitch. Lower the floor if creaky low notes are missed; "
        + "raise the ceiling if your highest pitch is cut off.",
        el("div", { class: "va-band-fields", children: [
          floor, el("span", { class: "va-band-fields__to", text: "to" }), ceiling,
        ] }), status.pitchRange.root),
      settingRow(null,
        "Whole recording measures F1–F3 across every voiced frame, which keeps results comparable with older "
        + "sessions. Both adds a set for each vowel.", formantMode.root, status.formantMode.root),
      settingRow(null,
        "Energy heuristic finds /s/ and /z/ by their high-frequency energy. Word-gated looks only inside "
        + "transcribed words and needs transcription. Off skips it, which suits noisy or compressed recordings.",
        sibilant.root, status.sibilant.root),
      transcription.root,
      buildReferencesSection(),
    ]),
    section("storage", "Storage and backup", device.storage, "browser"),
    section("runtime", "Analysis runtime", device.runtime, "browser"),
    section("remote", "Remote access", [accessKey.root], "native"),
    section("layout", "Layout and setup", [
      buildReminderSection(),
      settingRow("Per-surface panel layout",
        "Home, Studio, and Practice each remember their own panel order, hidden panels, and added blocks. Use Customize on a surface to rearrange panels.",
        button({ label: "Reset all layouts", kind: "secondary", dense: true, onPress: resetLayouts }), status.layouts.root),
    ]),
  ];

  const profile = buildProfileSection();
  profile.id = "settings-profile";
  ui.layout = settingsLayout(profile, sections);
  ui.body.appendChild(ui.layout.root);
  window.addEventListener("online", refreshSummaries);
  window.addEventListener("offline", refreshSummaries);

  view.append(ui.outline, main);
  state.built = true;
}

function refreshSummaries() {
  if (!state.built) return;
  const pages = { home: genderPrefs.overrideMode("home"), studio: genderPrefs.overrideMode("studio"), practice: genderPrefs.overrideMode("practice") };
  const online = navigator.onLine;
  const shown = deviceState();
  const labels = { formant_mode: optionLabel(FORMANT_MODES)(state.analysis.formant_mode), sibilant_method: optionLabel(SIBILANT_METHODS)(state.analysis.sibilant_method) };
  rows.display.setSummary(S.displaySummary(state.showClassification, pages, state.display.resonance_unit));
  rows.analysis.setSummary(S.analysisSummary(state.analysis, analysisDefaults({}), key => labels[key]));
  rows.storage.setSummary(S.storageSummary(shown.usage, shown.unindexed));
  rows.runtime.setSummary(S.runtimeSummary(shown.runtime, online));
  rows.remote.setSummary(S.remoteSummary(!!ui.authKeyInput.value.trim(), state.authRequired));
  rows.layout.setSummary(S.layoutSummary(prefs.get()?.layout ?? undefined));
  ui.layout.showOnline(online);
}

// ── interactions ────────────────────────────────────────────────────────────
// The pitch range as typed, for the field being validated or saved to pair with the other one.
function typedPitchRange() {
  return { pitch_floor: parseFloat(ui.pitchFloorInput.value), pitch_ceiling: parseFloat(ui.pitchCeilingInput.value) };
}

// Saves a range both fields accept; a field that does not says why under it (pitchField).
function savePitchRange(next: { pitch_floor: number; pitch_ceiling: number }) {
  var range = (a: AnalysisDefaults) => ({ pitch_floor: a.pitch_floor, pitch_ceiling: a.pitch_ceiling });
  void saveSetting(status.pitchRange, () => range(state.analysis), r => { Object.assign(state.analysis, r); }, next,
    r => application.updateConfig(r), r => "Still " + r.pitch_floor + "–" + r.pitch_ceiling + " Hz.");
}

// The switch also resets every page-level gender-coding exception (genderPrefs.setGlobal), so
// the global switch visibly applies everywhere.
function toggleGender() {
  void saveSetting(status.gender, () => state.showClassification, on => { state.showClassification = on; showBandUnits(); },
    !state.showClassification, on => genderPrefs.setGlobal(on), on => "Gender coding is still " + (on ? "on" : "off") + ".");
}

function showBandUnits() {
  setProfileDisplay({ coding: state.showClassification, resonanceUnit: state.display.resonance_unit });
}

function resetLayouts() {
  status.layouts.saving();
  prefs.patch({ layout: { home: [], studio: [], practice: [] } }).then(function () {
    status.layouts.saved();
    refreshSummaries();
  }).catch(function (err) {
    console.warn("Layout reset failed", err);
    status.layouts.failed("Your layouts are unchanged.", resetLayouts);
  });
}

// ── sync controls to state ──────────────────────────────────────────────────
function syncControls() {
  ui.gender.classList.toggle("on", state.showClassification);
  ui.gender.setAttribute("aria-checked", state.showClassification ? "true" : "false");
  syncSeg(ui.unitSeg, state.display.resonance_unit);
  syncSeg(ui.zoomSeg, state.display.default_timeline_zoom);
  if (ui.whisperModelSelect.value !== state.whisperModel) ui.whisperModelSelect.value = state.whisperModel;
  if (ui.whisperBackendSelect.value !== state.whisperBackend) ui.whisperBackendSelect.value = state.whisperBackend;
  syncNumber(ui.pitchFloorInput, state.analysis.pitch_floor);
  syncNumber(ui.pitchCeilingInput, state.analysis.pitch_ceiling);
  if (ui.formantModeSelect.value !== state.analysis.formant_mode) ui.formantModeSelect.value = state.analysis.formant_mode;
  if (ui.sibilantMethodSelect.value !== state.analysis.sibilant_method) ui.sibilantMethodSelect.value = state.analysis.sibilant_method;
  refreshSummaries();
  showBackendWarning(ui.backendWarning, state.environment === "http", state.capabilities, state.whisperBackend);
}

// Leaves an entry the user is still correcting (such as an empty field) as typed.
function syncNumber(input: HTMLInputElement, value: number) {
  if (Number.isFinite(value) && parseFloat(input.value) !== value) input.value = String(value);
}

// ── load + activation ───────────────────────────────────────────────────────
// A page that could not read the saved settings shows none of them, so no control can save a
// fallback value over them.
function showLoadFailure(failed: boolean) {
  ui.body.hidden = failed;
  ui.loadNotice.replaceChildren(...(failed ? [notice({
    kind: "error", title: "Settings load failed",
    caption: "Your saved settings couldn't be read, so they can't be changed until they load.",
    actions: [{ label: "Try again", onPress: () => { void load(); } }],
  })] : []));
}

function load() {
  var prefsState = prefs.get();
  return Promise.all([
    application.getConfig(),
    application.getProfiles(),
    prefsState ? Promise.resolve(prefsState) : prefs.load(),
    application.getCapabilities(),
  ]).then(function ([cfg, prof, pr, capabilities]) {
    state.environment = capabilities.environment;
    ui.buildChip.replaceChildren(chip({ text: state.environment === "http" ? "Local server" : "Browser version" }));
    view.querySelectorAll<HTMLElement>("[data-native-settings]").forEach(section => {
      section.hidden = state.environment !== "http";
    });
    view.querySelectorAll<HTMLElement>("[data-browser-settings]").forEach(section => {
      section.hidden = state.environment !== "browser";
    });
    const deviceLoaded = state.environment === "browser" ? loadDevice() : undefined;
    if (state.environment === "http") refreshReferences();
    state.showClassification = cfg.show_classification !== false;
    state.supportedWhisperModels = Array.isArray(cfg.supported_models) && cfg.supported_models.length
      ? cfg.supported_models
      : [WHISPER_MODEL_FALLBACK];
    state.supportedWhisperBackends = Array.isArray(cfg.supported_backends) && cfg.supported_backends.length
      ? cfg.supported_backends
      : [WHISPER_BACKEND_FALLBACK];
    state.whisperModel = cfg.whisper_model || state.supportedWhisperModels[0] || WHISPER_MODEL_FALLBACK;
    state.whisperBackend = cfg.whisper_backend || WHISPER_BACKEND_FALLBACK;
    state.analysis = analysisDefaults(cfg.analysis_settings || {});
    // A server that predates the capabilities field leaves this null, which
    // backendAvailability reads as all-available (never brick the selector).
    // A PRESENT-but-malformed report gets the same all-available treatment,
    // but unlike the old-server case it is a server schema regression —
    // leave a breadcrumb instead of letting the gating no-op untraceably.
    if (L.capabilitiesMalformed(cfg.capabilities)) {
      console.warn("Settings: /config capabilities is malformed; treating every backend as available.");
    }
    state.capabilities = cfg.capabilities || null;
    state.display = displayChoices(pr);
    populateOptions(ui.whisperModelSelect, state.supportedWhisperModels);
    // Word-gated needs transcription: the browser build has none, and an installed app
    // may lack every Whisper backend. A saved Word-gated default stays selectable.
    var canGate = state.environment === "http"
      && (L.backendAvailability(state.capabilities, "auto").available || state.analysis.sibilant_method === "word_gated");
    populateOptions(ui.sibilantMethodSelect, SIBILANT_METHODS
      .filter(function (m) { return m.value !== "word_gated" || canGate; })
      .map(function (m) { return m.value; }), optionLabel(SIBILANT_METHODS));
    populateBackendOptions(ui.whisperBackendSelect, state.supportedWhisperBackends, state.capabilities,
      state.whisperBackend);
    syncControls();
    showLoadFailure(false);
    if (state.environment === "http") {
      loadAuthStatus(ui.authKeyInput, ui.authStatus).then(required => { state.authRequired = required; refreshSummaries(); });
    }
    return Promise.all([deviceLoaded, loadProfileSection({
      profiles: prof.profiles || [], profileKey: cfg.goal_profile || PROFILE_FALLBACK, chosen: cfg.goal_profile_chosen,
      overrides: pr.target_overrides || {}, coding: state.showClassification, resonanceUnit: state.display.resonance_unit,
    })]);
  }).catch(function (err) {
    console.warn("Settings load failed", err);
    showLoadFailure(true);
  });
}

function activate() {
  if (state.built) { load(); return; }
  build();
  const main = view.querySelector("main")!;
  load().then(function () { ui.outline.remove(); main.hidden = false; });
}
function isActive() { return (window.location.hash || "").replace(/^#/, "") === "settings"; }
window.addEventListener("hashchange", function () { if (isActive()) activate(); });
if (isActive()) activate();

export const settings = { activate };
