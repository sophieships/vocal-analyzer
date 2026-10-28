import * as L from './settings-logic';
import { el } from './shared/dom-helpers';
import { prefs, type Preferences } from './prefs';
import { genderPrefs } from './gender-prefs';
import { application } from './application/bootstrap';
import { loadAuthStatus, onAuthKeyChange } from './settings-access-key';
import { buildReferencesSection, refreshReferences } from './settings-references';
import { buildDeviceSections, loadDevice } from './settings-device';
import { buildReminderSection } from './settings-reminder';
import { buildMoreSection } from './settings-more';
import { buildSeg, optionLabel, populateOptions, settingRow, syncSeg, type Segment } from './settings-row';
import { populateBackendOptions } from './settings-whisper-backend';
import type { Contracts } from './application/contracts';
import { analysisDefaults, FORMANT_MODES, SIBILANT_METHODS, type AnalysisDefaults } from './settings-analysis-defaults';
import { buildProfileSection, loadProfileSection, setProfileDisplay } from './settings-profile';
import { patchPreferences, saveChange } from './settings-save';
import { chip } from './components/chip';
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
  pitchError: HTMLDivElement;
  formantModeSelect: HTMLSelectElement;
  sibilantMethodSelect: HTMLSelectElement;
  authKeyInput: HTMLInputElement;
  authStatus: HTMLDivElement;
  buildChip: HTMLElement;
  loadNotice: HTMLDivElement;
  body: HTMLDivElement;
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
};
let ui = {} as SettingsControls;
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
  ui.whisperModelSelect = el("select", { class: "sel", attrs: { "aria-label": "Whisper model" },
    on: { change: function () {
      void saveSetting(status.whisperModel, () => state.whisperModel, m => { state.whisperModel = m; }, this.value,
        m => application.updateConfig({ whisper_model: m }), m => "Still " + m + ".");
    } } });
  ui.whisperBackendSelect = el("select", { class: "sel", attrs: { "aria-label": "Whisper backend" },
    on: { change: function () {
      void saveSetting(status.whisperBackend, () => state.whisperBackend, b => { state.whisperBackend = b; }, this.value,
        b => application.updateConfig({ whisper_backend: b }), b => "Still " + L.whisperOptionLabel(b) + ".");
    } } });
  ui.backendWarning = el("p", { class: "set-help", attrs: { hidden: true } });

  ui.pitchFloorInput = el("input", { class: "num", attrs: { inputmode: "decimal", "aria-label": "Pitch floor" },
    on: { change: onPitchEdit } });
  ui.pitchCeilingInput = el("input", { class: "num", attrs: { inputmode: "decimal", "aria-label": "Pitch ceiling" },
    on: { change: onPitchEdit } });
  ui.pitchError = el("div", { class: "text-xs mt-1", style: "color:var(--rust)", attrs: { hidden: true } });
  ui.formantModeSelect = el("select", { class: "sel", attrs: { "aria-label": "Formant mode" },
    on: { change: function () {
      saveAnalysis(status.formantMode, "formant_mode", this.value as AnalysisDefaults['formant_mode'], optionLabel(FORMANT_MODES));
    } } });
  populateOptions(ui.formantModeSelect, FORMANT_MODES.map(function (m) { return m.value; }), optionLabel(FORMANT_MODES));
  ui.sibilantMethodSelect = el("select", { class: "sel", attrs: { "aria-label": "Sibilant analysis" },
    on: { change: function () {
      saveAnalysis(status.sibilant, "sibilant_method", this.value as AnalysisDefaults['sibilant_method'], optionLabel(SIBILANT_METHODS));
    } } });

  // Hidden until the first load has filled in the targets, the environment's sections and the
  // packages, so the page lays out once and a control does not move while it is being pressed.
  var main = el("main", { class: "va-settings", attrs: { hidden: true } });

  main.appendChild(el("header", { class: "va-settings__head", children: [
    el("div", { class: "va-settings__title", children: [
      el("h1", { class: "va-page", text: "Settings" }),
      ui.buildChip = el("span", {}),
    ] }),
    el("p", { class: "va-body", text: "Changes save as you make them, and confirm beside what you changed." }),
  ] }));
  ui.loadNotice = main.appendChild(el("div", {}));
  ui.body = main.appendChild(el("div", { attrs: { hidden: true } }));
  const body = ui.body;

  body.appendChild(buildProfileSection());

  // Display
  body.appendChild(el("section", { class: "reveal rule pt-7 pb-8", children: [
    el("p", { class: "kicker mb-2", text: "Display" }),
    settingRow("Gender coding",
      "Show the masculine / androgynous / feminine reference bands and position colouring. "
      + "Turn off to see raw values and your own target band only. Applies everywhere "
      + "immediately and clears any per-page gender-coding toggles.", ui.gender, status.gender.root),
    settingRow("Resonance unit",
      "How resonance reads across the app. Both are the same measurement; dispersion in hertz is the "
      + "default, centimetres when that's more intuitive.", ui.unitSeg, status.unit.root),
    settingRow("Default timeline zoom",
      "Where the Studio timeline opens. Phrase keeps contours legible on long recordings.", ui.zoomSeg, status.zoom.root),
  ] }));

  // Analysis defaults
  body.appendChild(el("section", { class: "reveal rule pt-7 pb-8", children: [
    el("p", { class: "kicker mb-2", text: "Analysis defaults" }),
    el("p", { class: "set-help mb-2", text:
      "Used by every new analysis and re-analysis from Home, Studio, and Practice. "
      + "Results you already have keep the settings they were analyzed with. Most voices need no change." }),
    el("div", { class: "set-row", children: [
      el("div", { class: "min-w-0", children: [
        el("div", { class: "set-label", text: "Pitch range" }),
        el("div", { class: "set-help", text:
          "Where the analyzer looks for your pitch. Lower the floor if creaky low notes are missed; "
          + "raise the ceiling if your highest pitch is cut off." }),
        ui.pitchError,
      ] }),
      el("div", { class: "flex items-center flex-wrap gap-2.5 shrink-0", children: [
        ui.pitchFloorInput, el("span", { class: "to", text: "–" }), ui.pitchCeilingInput,
        el("span", { class: "to", text: "Hz" }), status.pitchRange.root,
      ] }),
    ] }),
    settingRow("Formant mode",
      "Whole recording measures F1–F3 across every voiced frame, which keeps results comparable with older "
      + "sessions. Both adds a set for each vowel.", ui.formantModeSelect, status.formantMode.root),
    settingRow("Sibilant analysis",
      "Energy heuristic finds /s/ and /z/ by their high-frequency energy. Word-gated looks only inside "
      + "transcribed words and needs transcription. Off skips it, which suits noisy or compressed recordings.",
      ui.sibilantMethodSelect, status.sibilant.root),
  ] }));

  // Transcription
  body.appendChild(el("section", { class: "reveal rule pt-7 pb-8", attrs: { "data-native-settings": "", hidden: true }, children: [
    el("p", { class: "kicker mb-2", text: "Transcription" }),
    settingRow("Whisper backend",
      "Auto chooses the fastest available backend on this machine: MLX on native Apple Silicon when installed, faster-whisper elsewhere.",
      ui.whisperBackendSelect, status.whisperBackend.root),
    ui.backendWarning,
    settingRow("Whisper model",
      "Small is the default quality/speed balance for word timestamps. Smaller models are faster; larger models are heavier.",
      ui.whisperModelSelect, status.whisperModel.root),
  ] }));

  buildReferencesSection(body);

  // Remote access — the shared-secret access key for a tailscale-served
  // server. Client-local (stored per device in localStorage via auth-fetch).
  ui.authKeyInput = el("input", { class: "sel", attrs: {
    type: "password", autocomplete: "off", autocapitalize: "none",
    spellcheck: "false", placeholder: "Paste your access key",
    "aria-label": "Remote access key" },
    on: { change: function (e) { onAuthKeyChange(ui.authStatus, this.value); } } });
  ui.authStatus = el("div", { class: "set-help", text: "" });
  body.appendChild(el("section", { class: "reveal rule pt-7 pb-8", attrs: { "data-native-settings": "", hidden: true }, children: [
    el("p", { class: "kicker mb-2", text: "Remote access" }),
    settingRow("Access key",
      "Only needed when this server is exposed to your tailnet with a shared "
      + "secret (VOCAL_WEB_SECRET). Paste the same key here so uploads, saves, "
      + "and deletes are allowed from this device. Stored on this device only; "
      + "leave blank on a localhost server.",
      el("div", { class: "flex flex-col items-stretch gap-1 shrink-0", style: "min-width:16rem",
        children: [ui.authKeyInput, ui.authStatus] })),
  ] }));

  // An import can add preferences and settings. Reading them again applies them on every
  // surface and redraws this page from them.
  buildDeviceSections(body, function () {
    return Promise.all([prefs.reload(), genderPrefs.reloadGlobal()]).then(load);
  });
  buildReminderSection(body);

  // Layout
  body.appendChild(el("section", { class: "reveal rule pt-7 pb-8", children: [
    el("p", { class: "kicker mb-2", text: "Layout" }),
    settingRow("Per-surface panel layout",
      "Home, Studio, and Practice each remember their own panel order, hidden panels, and added blocks. Use Customize on a surface to rearrange panels.",
      el("button", { class: "btn-ghost rounded-lg px-4 h-11 text-sm shrink-0", text: "Reset all layouts", attrs: { type: "button" }, on: { click: resetLayouts } }),
      status.layouts.root),
  ] }));

  buildMoreSection(body);

  view.appendChild(main);
  state.built = true;
}

// ── interactions ────────────────────────────────────────────────────────────
// A pitch range saves when both numbers are valid; otherwise the field says why and what is still in effect.
function onPitchEdit() {
  var floor = parseFloat(ui.pitchFloorInput.value), ceiling = parseFloat(ui.pitchCeilingInput.value);
  var error = L.pitchRangeError(floor, ceiling);
  ui.pitchError.textContent = error ? error + " Not saved: still " + state.analysis.pitch_floor + "–" + state.analysis.pitch_ceiling + " Hz." : "";
  ui.pitchError.hidden = error === null;
  if (error) return;
  var range = (a: AnalysisDefaults) => ({ pitch_floor: a.pitch_floor, pitch_ceiling: a.pitch_ceiling });
  void saveSetting(status.pitchRange, () => range(state.analysis), r => { Object.assign(state.analysis, r); }, { pitch_floor: floor, pitch_ceiling: ceiling },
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
  // The saved Whisper backend is annotated and warned about, never rewritten. When even "auto"
  // is unavailable (backendAvailability fails open, so every known backend is reported
  // missing), nothing on this machine can transcribe, which the warning says instead.
  var unavailable = state.environment === "http" && !L.backendAvailability(state.capabilities, state.whisperBackend).available;
  ui.backendWarning.hidden = !unavailable;
  ui.backendWarning.textContent = !unavailable ? ""
    : !L.backendAvailability(state.capabilities, "auto").available
      ? "No Whisper backend is installed on this machine — transcription is unavailable."
      : "Your saved Whisper backend (" + L.whisperOptionLabel(state.whisperBackend)
        + ") isn't installed on this machine — install it or pick another.";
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
    if (state.environment === "http") loadAuthStatus(ui.authKeyInput, ui.authStatus);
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
  load().then(function () { main.hidden = false; });
}
function isActive() { return (window.location.hash || "").replace(/^#/, "") === "settings"; }
window.addEventListener("hashchange", function () { if (isActive()) activate(); });
if (isActive()) activate();

export const settings = { activate };
