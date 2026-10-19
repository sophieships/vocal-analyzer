import * as L from './settings-logic';
import * as authApi from './auth-fetch';
import { el, errorMessage, triggerDownload } from './dom-helpers';
import { prefs, type Preferences, type PreferencesPatch } from './prefs';
import { genderPrefs } from './gender-prefs';
import { application, device } from './application/bootstrap';
import type { DeviceOperations } from './application/device';
import * as DL from './device-logic';
import { createPackageControls } from './packages/controls';
import { practiceReminderIcs, type ReminderFrequency } from './practice-reminder';
import { PackageDamagedError } from './packages/installer';
import { ApplicationError } from './application/contracts';
import type { Contracts } from './application/contracts';
import { effectiveBand } from './application/targets';
import catalog from './application/catalog.json';

const view = document.getElementById('settings-view')!;
type Segment = HTMLDivElement & {_buttons: HTMLButtonElement[]};
interface SettingsControls {
  profileSelect: HTMLSelectElement;
  bandsHost: HTMLDivElement;
  gender: HTMLDivElement;
  unitSeg: Segment;
  zoomSeg: Segment;
  whisperModelSelect: HTMLSelectElement;
  whisperBackendSelect: HTMLSelectElement;
  pitchFloorInput: HTMLInputElement;
  pitchCeilingInput: HTMLInputElement;
  pitchError: HTMLDivElement;
  formantModeSelect: HTMLSelectElement;
  sibilantMethodSelect: HTMLSelectElement;
  status: HTMLParagraphElement;
  resetBtn: HTMLButtonElement;
  saveBtn: HTMLButtonElement;
  authKeyInput: HTMLInputElement;
  authStatus: HTMLDivElement;
}
// The saved analysis settings that Settings edits; the rest of
// /config analysis_settings is not user-editable here.
interface AnalysisDefaults {
  pitch_floor: number;
  pitch_ceiling: number;
  formant_mode: NonNullable<Contracts['ConfigUpdate']['formant_mode']>;
  sibilant_method: NonNullable<Contracts['ConfigUpdate']['sibilant_method']>;
}
interface DisplayChoices {
  resonance_unit: 'dispersion_hz' | 'vtl_cm';
  default_timeline_zoom: 'phrase' | 'full';
}
interface SettingsState {
  built: boolean;
  environment: 'http' | 'browser';
  profiles: Contracts['Profiles']['profiles'];
  defaultProfile: string;
  profileKey: string;
  profileSelected: boolean;
  showClassification: boolean;
  whisperModel: string;
  whisperBackend: string;
  supportedWhisperModels: string[];
  supportedWhisperBackends: string[];
  capabilities: Contracts['AppConfig']['capabilities'] | null;
  loadedProfileKey: string;
  loadedShowClassification: boolean;
  loadedWhisperModel: string;
  loadedWhisperBackend: string;
  analysis: AnalysisDefaults;
  loadedAnalysis: AnalysisDefaults;
  configLoadFailed: boolean;
  overrides: NonNullable<Preferences['target_overrides']>;
  display: DisplayChoices;
  // The saved preferences the form was built from, so Save sends only what the user changed.
  loadedOverrides: NonNullable<Preferences['target_overrides']>;
  loadedDisplay: DisplayChoices;
  bands: Record<string, L.Band>;
  baseline: string | null;
  saving: boolean;
}

var PROFILE_FALLBACK = "feminine_reference";
var WHISPER_MODEL_FALLBACK = "small";
var WHISPER_BACKEND_FALLBACK = "auto";
// Reset to defaults restores the values a fresh install analyzes with.
function analysisDefaults(settings: Partial<Contracts['AnalysisSettings']>): AnalysisDefaults {
  var fresh = catalog.config.analysis_settings;
  // The config never saves per_vowel alone, though AnalysisSettings allows it.
  var formantMode = FORMANT_MODES.find(function (m) { return m.value === settings.formant_mode; });
  return {
    pitch_floor: settings.pitch_floor ?? fresh.pitch_floor,
    pitch_ceiling: settings.pitch_ceiling ?? fresh.pitch_ceiling,
    formant_mode: formantMode ? formantMode.value : fresh.formant_mode as AnalysisDefaults['formant_mode'],
    sibilant_method: settings.sibilant_method ?? fresh.sibilant_method as AnalysisDefaults['sibilant_method'],
  };
}
var FORMANT_MODES: {value: AnalysisDefaults['formant_mode']; label: string}[] = [
  { value: "both", label: "Both" },
  { value: "whole", label: "Whole recording" },
];
var SIBILANT_METHODS: {value: AnalysisDefaults['sibilant_method']; label: string}[] = [
  { value: "energy", label: "Energy heuristic" },
  { value: "word_gated", label: "Word-gated" },
  { value: "off", label: "Off" },
];

// Presentation copy for the editable, composable target metrics. The keys
// match the effective-profile / target_overrides keys.
var METRICS = [
  {
    key: "pitch",
    label: "Speaking pitch (median F0)",
    help: "Externally anchored to speaking-F0 perception research — the most validated lever.",
    vtl: false,
  },
  {
    key: "resonance",
    label: "Resonance — formant dispersion",
    help: "The canonical, vowel-independent resonance metric (Reby & McComb 2003). "
      + "Vocal-tract length (cm) is the same measurement; pick the unit under Display.",
    vtl: true,
  },
  {
    key: "expressiveness",
    label: "Expressiveness (pitch variation)",
    help: "Pitch standard deviation in semitones — how much your pitch moves while "
      + "speaking. No gendered reference range; the default is a broad continuity "
      + "target that you can reshape for your own goal.",
    vtl: false,
  },
];


// ── state ──────────────────────────────────────────────────────────────────
var state: SettingsState = {
  built: false,
  environment: 'browser',
  profiles: [],          // [{key, display_name, target_bands}]
  defaultProfile: PROFILE_FALLBACK,
  profileKey: PROFILE_FALLBACK,
  profileSelected: false,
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
  // What /config last reported — the config-write baseline, so save() only
  // PUTs /config when one of these scalar config values actually changed.
  loadedProfileKey: PROFILE_FALLBACK,
  loadedShowClassification: true,
  loadedWhisperModel: WHISPER_MODEL_FALLBACK,
  loadedWhisperBackend: WHISPER_BACKEND_FALLBACK,
  analysis: analysisDefaults({}),
  loadedAnalysis: analysisDefaults({}),
  configLoadFailed: false,
  overrides: {},         // {metric: {low, high}} from preferences
  display: { resonance_unit: "dispersion_hz", default_timeline_zoom: "phrase" },
  loadedOverrides: {},
  loadedDisplay: { resonance_unit: "dispersion_hz", default_timeline_zoom: "phrase" },
  bands: {},             // {metric: {low, high}} the edited values
  baseline: null,        // serialized snapshot for dirty detection
  saving: false,
};
let ui = {} as SettingsControls;
// Browser-only storage, backup and package controls (sections marked data-browser-settings).
interface DeviceControls {
  usage: HTMLParagraphElement;
  persistence: HTMLParagraphElement;
  persistBtn: HTMLButtonElement;
  backupStatus: HTMLParagraphElement;
  importInput: HTMLInputElement;
  unindexedRow: HTMLDivElement;
  unindexedText: HTMLDivElement;
  unindexedStatus: HTMLParagraphElement;
  packages: HTMLDivElement;
}
let deviceUi = {} as DeviceControls;
// Speaker-reference controls (installed app only, a data-native-settings section).
interface ReferenceControls {
  list: HTMLUListElement;
  form: HTMLFormElement;
  name: HTMLInputElement;
  file: HTMLInputElement;
  status: HTMLParagraphElement;
}
let referenceUi = {} as ReferenceControls;
let deviceOps: DeviceOperations | null = null;

function profileByKey(key: string) {
  for (var i = 0; i < state.profiles.length; i++) {
    if (state.profiles[i].key === key) return state.profiles[i];
  }
  return null;
}

// {metric: {low, high}} the selected profile targets by default (no overrides).
function profileDefaults(key: string) {
  var p = profileByKey(key);
  var out: Record<string, L.Band> = {};
  if (p && p.target_bands) {
    Object.keys(p.target_bands).forEach(function (m) {
      var b = p!.target_bands[m];
      if (b) out[m] = { low: b.low, high: b.high };
    });
  }
  return out;
}

// The band Practice scores against with these overrides, for each metric the
// profile targets.
function bandsFor(overrides: SettingsState["overrides"]) {
  var defs = profileDefaults(state.profileKey);
  var bands: Record<string, L.Band> = {};
  Object.keys(defs).forEach(function (m) {
    bands[m] = effectiveBand(defs[m], overrides[m]);
  });
  return bands;
}

// Edited bands start as the bands the saved overrides give.
function initBands() {
  state.bands = bandsFor(state.overrides);
}

function displayChoices(pr: Preferences): DisplayChoices {
  return {
    resonance_unit: pr.display && pr.display.resonance_unit === "vtl_cm" ? "vtl_cm" : "dispersion_hz",
    default_timeline_zoom: pr.display && pr.display.default_timeline_zoom === "full" ? "full" : "phrase",
  };
}

// A stable serialization of everything that gets persisted, for dirty checks.
function snapshot(display = state.display, bands = state.bands) {
  return JSON.stringify({
    profile: state.profileKey,
    profileSelected: state.profileSelected,
    gender: state.showClassification,
    whisper_model: state.whisperModel,
    whisper_backend: state.whisperBackend,
    analysis: state.analysis,
    display: display,
    overrides: L.diffOverrides(profileDefaults(state.profileKey), bands),
  });
}
function isDirty() { return state.baseline !== null && snapshot() !== state.baseline; }

function analysisChanged() {
  return JSON.stringify(state.analysis) !== JSON.stringify(state.loadedAnalysis);
}

function bandsValid() {
  return Object.keys(state.bands).every(function (m) {
    var b = state.bands[m];
    return L.validateBand(b.low, b.high).ok;
  });
}

// ── build (static skeleton; data fills in via render) ───────────────────────
function build() {
  while (view.firstChild) view.removeChild(view.firstChild);

  ui.profileSelect = el("select", { class: "sel", attrs: { "aria-label": "Base profile" },
    on: { change: function (e) { onProfileChange(this.value); } } });
  ui.bandsHost = el("div", {});
  ui.gender = el("div", { class: "switch", attrs: { role: "switch", tabindex: "0", "aria-checked": "true", "aria-label": "Gender coding" },
    on: { click: toggleGender, keydown: function (e) {
      if (e.key === " " || e.key === "Enter") { e.preventDefault(); toggleGender(); }
    } } });
  ui.unitSeg = buildSeg([
    { value: "dispersion_hz", label: "Formant dispersion (Hz)" },
    { value: "vtl_cm", label: "Vocal tract length (cm)" },
  ], function (v) { state.display.resonance_unit = v; syncControls(); });
  ui.zoomSeg = buildSeg([
    { value: "phrase", label: "Phrase" },
    { value: "full", label: "Full recording" },
  ], function (v) { state.display.default_timeline_zoom = v; syncControls(); });
  ui.whisperModelSelect = el("select", { class: "sel", attrs: { "aria-label": "Whisper model" },
    on: { change: function (e) { state.whisperModel = this.value; syncControls(); } } });
  ui.whisperBackendSelect = el("select", { class: "sel", attrs: { "aria-label": "Whisper backend" },
    on: { change: function (e) { state.whisperBackend = this.value; syncControls(); } } });

  ui.pitchFloorInput = el("input", { class: "num", attrs: { inputmode: "decimal", "aria-label": "Pitch floor" },
    on: { change: function (e) { onPitchEdit("pitch_floor", this.value); } } });
  ui.pitchCeilingInput = el("input", { class: "num", attrs: { inputmode: "decimal", "aria-label": "Pitch ceiling" },
    on: { change: function (e) { onPitchEdit("pitch_ceiling", this.value); } } });
  ui.pitchError = el("div", { class: "text-xs mt-1", style: "color:var(--rust)", attrs: { hidden: true } });
  ui.formantModeSelect = el("select", { class: "sel", attrs: { "aria-label": "Formant mode" },
    on: { change: function (e) { state.analysis.formant_mode = this.value as AnalysisDefaults['formant_mode']; syncControls(); } } });
  populateOptions(ui.formantModeSelect, FORMANT_MODES.map(function (m) { return m.value; }), optionLabel(FORMANT_MODES));
  ui.sibilantMethodSelect = el("select", { class: "sel", attrs: { "aria-label": "Sibilant analysis" },
    on: { change: function (e) { state.analysis.sibilant_method = this.value as AnalysisDefaults['sibilant_method']; syncControls(); } } });

  ui.status = el("p", { class: "text-xs text-fog2", text: "" });
  ui.resetBtn = el("button", { class: "btn-ghost rounded-xl px-4 h-10 text-sm", text: "Reset to defaults",
    attrs: { type: "button" }, on: { click: resetDefaults } });
  ui.saveBtn = el("button", { class: "btn-amber rounded-xl px-5 h-10 text-sm", text: "Save changes",
    attrs: { type: "button" }, on: { click: save } });

  var main = el("main", { class: "va-settings max-w-[1040px] mx-auto px-6" });

  main.appendChild(el("section", { class: "reveal pt-9 pb-2", children: [
    el("a", { class: "nav-link inline-flex items-center gap-1.5 mb-4", text: "Back", attrs: { href: "#home" } }),
    el("h1", { class: "text-[1.7rem] font-700 tracking-tight", text: "Settings" }),
    el("p", { class: "text-fog mt-1.5", text:
      "Most changes apply across Studio, Practice, and Home when you press Save below. "
      + "Gender coding applies immediately." }),
  ] }));

  // Targets
  main.appendChild(el("section", { class: "reveal rule pt-7 pb-8", children: [
    el("div", { class: "flex items-center justify-between flex-wrap gap-3 mb-2", children: [
      el("p", { class: "kicker", text: "Targets · your goal bands" }),
      el("label", { class: "flex items-center flex-wrap gap-2.5 text-sm min-w-0 max-w-full", children: [
        el("span", { class: "text-fog2", text: "Base profile" }), ui.profileSelect,
      ] }),
      el("button", { class: "btn-ghost rounded-lg px-3 h-9 text-sm", attrs: { type: "button" },
        text: "Use this profile", on: { click: function () { state.profileSelected = true; syncControls(); } } }),
    ] }),
    el("p", { class: "set-help mb-2", text:
      "Your edits are layered on the selected profile — they set the shaded bands in Studio, "
      + "the ring on Practice, and the target line on Home." }),
    ui.bandsHost,
  ] }));

  // Display
  main.appendChild(el("section", { class: "reveal rule pt-7 pb-8", children: [
    el("p", { class: "kicker mb-2", text: "Display" }),
    settingRow("Gender coding",
      "Show the masculine / androgynous / feminine reference bands and position colouring. "
      + "Turn off to see raw values and your own target band only. Applies everywhere "
      + "immediately and clears any per-page gender-coding toggles.", ui.gender),
    settingRow("Resonance unit",
      "How resonance reads across the app. Both are the same measurement; dispersion in hertz is the "
      + "default, centimetres when that's more intuitive.", ui.unitSeg),
    settingRow("Default timeline zoom",
      "Where the Studio timeline opens. Phrase keeps contours legible on long recordings.", ui.zoomSeg),
  ] }));

  // Analysis defaults
  main.appendChild(el("section", { class: "reveal rule pt-7 pb-8", children: [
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
      el("div", { class: "flex items-center gap-2.5 shrink-0", children: [
        ui.pitchFloorInput, el("span", { class: "to", text: "–" }), ui.pitchCeilingInput,
        el("span", { class: "to", text: "Hz" }),
      ] }),
    ] }),
    settingRow("Formant mode",
      "Whole recording measures F1–F3 across every voiced frame, which keeps results comparable with older "
      + "sessions. Both adds a set for each vowel.", ui.formantModeSelect),
    settingRow("Sibilant analysis",
      "Energy heuristic finds /s/ and /z/ by their high-frequency energy. Word-gated looks only inside "
      + "transcribed words and needs transcription. Off skips it, which suits noisy or compressed recordings.",
      ui.sibilantMethodSelect),
  ] }));

  // Transcription
  main.appendChild(el("section", { class: "reveal rule pt-7 pb-8", attrs: { "data-native-settings": "", hidden: true }, children: [
    el("p", { class: "kicker mb-2", text: "Transcription" }),
    settingRow("Whisper backend",
      "Auto chooses the fastest available backend on this machine: MLX on native Apple Silicon when installed, faster-whisper elsewhere.",
      ui.whisperBackendSelect),
    settingRow("Whisper model",
      "Small is the default quality/speed balance for word timestamps. Smaller models are faster; larger models are heavier.",
      ui.whisperModelSelect),
  ] }));

  buildReferencesSection(main);

  // Remote access — the shared-secret access key for a tailscale-served
  // server. Client-local (stored per device in localStorage via auth-fetch),
  // so it saves on edit independently of the one-save form below.
  ui.authKeyInput = el("input", { class: "sel", attrs: {
    type: "password", autocomplete: "off", autocapitalize: "none",
    spellcheck: "false", placeholder: "Paste your access key",
    "aria-label": "Remote access key" },
    on: { change: function (e) { onAuthKeyChange(this.value); } } });
  ui.authStatus = el("div", { class: "set-help", text: "" });
  main.appendChild(el("section", { class: "reveal rule pt-7 pb-8", attrs: { "data-native-settings": "", hidden: true }, children: [
    el("p", { class: "kicker mb-2", text: "Remote access" }),
    settingRow("Access key",
      "Only needed when this server is exposed to your tailnet with a shared "
      + "secret (VOCAL_WEB_SECRET). Paste the same key here so uploads, saves, "
      + "and deletes are allowed from this device. Stored on this device only; "
      + "leave blank on a localhost server.",
      el("div", { class: "flex flex-col items-stretch gap-1 shrink-0", style: "min-width:16rem",
        children: [ui.authKeyInput, ui.authStatus] })),
  ] }));

  buildDeviceSections(main);
  buildReminderSection(main);

  // Layout
  main.appendChild(el("section", { class: "reveal rule pt-7 pb-8", children: [
    el("p", { class: "kicker mb-2", text: "Layout" }),
    settingRow("Per-surface panel layout",
      "Home, Studio, and Practice each remember their own panel order, hidden panels, and added blocks. Use Customize on a surface to rearrange panels.",
      el("button", { class: "btn-ghost rounded-lg px-4 h-9 text-sm shrink-0", text: "Reset all layouts", attrs: { type: "button" }, on: { click: resetLayouts } })),
  ] }));

  // Save bar
  main.appendChild(el("section", { class: "reveal rule pt-6 pb-16", children: [
    el("div", { class: "flex items-center justify-between flex-wrap gap-4", children: [
      ui.status,
      el("div", { class: "flex items-center flex-wrap gap-3", children: [ui.resetBtn, ui.saveBtn] }),
    ] }),
  ] }));

  view.appendChild(main);
  state.built = true;
}

function buildDeviceSections(main: HTMLElement) {
  const button = (text: string, onClick: () => void) => el("button", {
    class: "btn-ghost rounded-lg px-4 h-9 text-sm shrink-0", text, attrs: { type: "button" }, on: { click: onClick } });
  deviceUi.usage = el("p", { class: "text-sm", text: "Checking storage use…" });
  deviceUi.persistence = el("p", { class: "set-help", attrs: { role: "status" } });
  deviceUi.persistBtn = button("Keep storage persistent", requestPersistence);
  deviceUi.persistBtn.style.visibility = "hidden";
  // The Storage use row is as tall from the start as once the store has answered, so the
  // Backup buttons below it stay where a reader first sees them.
  const usageSizes = [
    DL.usageText({ usage: null, quota: null, persistence: "unavailable" }),
    DL.usageText({ usage: 888e6, quota: 888e9, persistence: "unavailable" }),
  ];
  const persistenceSizes = (["persistent", "best-effort", "denied", "unavailable"] as const).map(DL.persistenceText);
  deviceUi.backupStatus = el("p", { class: "set-help", attrs: { role: "status" } });
  deviceUi.importInput = el("input", { attrs: { type: "file", accept: ".vab", hidden: true, "aria-label": "Backup file" },
    on: { change: function () { if (this.files && this.files[0]) importBackup(this.files[0]); } } });
  deviceUi.unindexedText = el("div", { class: "set-help" });
  deviceUi.unindexedStatus = el("p", { class: "set-help", attrs: { role: "status" } });
  deviceUi.unindexedRow = el("div", { class: "set-row", children: [
    el("div", { class: "min-w-0", children: [
      el("div", { class: "set-label", text: "Files without a database entry" }), deviceUi.unindexedText, deviceUi.unindexedStatus,
    ] }),
    el("div", { class: "flex flex-wrap gap-2 shrink-0", children: [
      button("Download files", downloadUnindexed), button("Delete files", deleteUnindexed),
    ] }),
  ] });
  deviceUi.unindexedRow.hidden = true;
  deviceUi.packages = el("div", {});

  main.appendChild(el("section", { class: "reveal rule pt-7 pb-8", attrs: { "data-browser-settings": "", hidden: true }, children: [
    el("p", { class: "kicker mb-2", text: "Storage on this device" }),
    settingRow("Storage use",
      "Recordings, analysis results and downloaded packages are stored in this browser, not on a server. "
      + "Unless storage is persistent, the browser can delete them when the device runs low on space.",
      el("div", { class: "flex flex-col items-end gap-2 shrink-0", style: "max-width:22rem",
        children: [reserveSpace(deviceUi.usage, "text-sm", usageSizes),
          reserveSpace(deviceUi.persistence, "set-help", persistenceSizes), deviceUi.persistBtn] })),
    settingRow("Backup",
      "Export saves every recording with its audio and results, your preferences and your practice records in one .vab file. "
      + "Import adds the recordings from a backup that are not on this device; it never replaces data saved here.",
      el("div", { class: "flex flex-col items-end gap-2 shrink-0", style: "max-width:22rem", children: [
        el("div", { class: "flex flex-wrap gap-2", children: [
          button("Export backup", exportBackup),
          button("Import backup", () => deviceUi.importInput.click()),
        ] }),
        deviceUi.importInput, deviceUi.backupStatus,
      ] })),
    deviceUi.unindexedRow,
  ] }));

  main.appendChild(el("section", { class: "reveal rule pt-7 pb-8", attrs: { "data-browser-settings": "", hidden: true }, children: [
    el("p", { class: "kicker mb-2", text: "Downloaded packages" }),
    el("p", { class: "set-help mb-2", text:
      "Analysis runs in this browser with packages downloaded from this site. They are stored with your recordings." }),
    deviceUi.packages,
  ] }));
}

// Practice reminder: an opt-in recurring calendar event (#403). The calendar
// app keeps and fires it, so nothing is stored here and the one-save form is
// not involved.
const WEEKDAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

function buildReminderSection(main: HTMLElement) {
  const frequency = el("select", { class: "sel", attrs: { "aria-label": "Reminder frequency" } });
  frequency.appendChild(el("option", { text: "Every day", attrs: { value: "daily" } }));
  frequency.appendChild(el("option", { text: "Once a week", attrs: { value: "weekly" } }));
  const weekday = el("select", { class: "sel", attrs: { "aria-label": "Reminder day", hidden: true } });
  WEEKDAYS.forEach(function (name, index) {
    weekday.appendChild(el("option", { text: name, attrs: { value: index } }));
  });
  weekday.value = String(new Date().getDay());
  frequency.addEventListener("change", function () { weekday.hidden = frequency.value !== "weekly"; });
  const time = el("input", { class: "sel", attrs: { type: "time", value: "18:00", required: true, "aria-label": "Reminder time" } });
  const status = el("p", { class: "set-help", attrs: { role: "status" } });

  function download() {
    if (!time.value) { status.textContent = "Choose a time for the reminder."; return; }
    const ics = practiceReminderIcs({
      frequency: frequency.value as ReminderFrequency,
      time: time.value.slice(0, 5),
      weekday: Number(weekday.value),
      timeZone: Intl.DateTimeFormat().resolvedOptions().timeZone,
      now: new Date(),
      uid: Date.now().toString(36) + "-" + Math.random().toString(36).slice(2) + "@vocal-analyzer",
      url: window.location.origin + window.location.pathname + "#practice",
    });
    downloadBlob(new Blob([ics], { type: "text/calendar" }), "practice-reminder.ics");
    status.textContent = "Open the downloaded file to add the event to your calendar, or import it there. "
      + "In Google Calendar on a computer, use Settings, then Import & export.";
  }

  main.appendChild(el("section", { class: "reveal rule pt-7 pb-8", children: [
    el("h2", { class: "kicker mb-2", text: "Practice reminder" }),
    settingRow("Add a practice reminder",
      "If a nudge would help, download a calendar event that invites you to practise at a time you choose. "
      + "Your calendar app keeps the reminder, so you can move or delete it there; this app stores nothing about it.",
      el("div", { class: "flex flex-col items-end gap-2 min-w-0", style: "max-width:min(22rem,100%)", children: [
        el("div", { class: "flex flex-wrap justify-end gap-2", children: [frequency, weekday, time] }),
        el("button", { class: "btn-ghost rounded-lg px-4 h-9 text-sm", text: "Add a practice reminder",
          attrs: { type: "button" }, on: { click: download } }),
        status,
      ] })),
  ] }));
}

// Speaker references: the enrolled voices speaker similarity compares an
// analysis against. Installed app only. Enrolling and deleting apply at once,
// outside the one-save form.
function buildReferencesSection(main: HTMLElement) {
  referenceUi.list = el("ul", { attrs: { id: "reference-list", "aria-label": "Enrolled references" } });
  referenceUi.name = el("input", { class: "sel", attrs: {
    id: "reference-name", name: "name", type: "text", maxlength: 64, autocomplete: "off",
    placeholder: "Name", "aria-label": "Reference name" } });
  referenceUi.file = el("input", { class: "text-sm", attrs: {
    id: "reference-file", name: "file", type: "file", accept: "audio/*", "aria-label": "Reference audio" } });
  referenceUi.form = el("form", { class: "flex flex-col items-stretch gap-2 shrink-0", style: "min-width:16rem",
    attrs: { id: "reference-form" }, on: { submit: enrollReference }, children: [
      referenceUi.name, referenceUi.file,
      el("button", { class: "btn-ghost rounded-lg px-4 h-9 text-sm", text: "Enroll", attrs: { type: "submit" } }),
    ] });
  referenceUi.status = el("p", { class: "set-help", attrs: { id: "reference-status", role: "status" } });
  main.appendChild(el("section", { class: "reveal rule pt-7 pb-8", attrs: { "data-native-settings": "", hidden: true }, children: [
    el("p", { class: "kicker mb-2", text: "Speaker references" }),
    el("p", { class: "set-help mb-2", text:
      "A reference is an enrolled recording of a voice. Speaker similarity compares an analysis against it when "
      + "the analysis names it, with --speaker-reference on the command line. Enrolling and deleting apply immediately." }),
    referenceUi.list,
    settingRow("Enroll a reference", "Name it and choose an audio file of the voice.", referenceUi.form),
    referenceUi.status,
  ] }));
}

function setReferenceStatus(message: string, isError = false) {
  referenceUi.status.textContent = message;
  referenceUi.status.style.color = isError ? "var(--rust)" : "";
}

function renderReferences(references: Contracts["ReferenceList"]["references"]) {
  referenceUi.list.replaceChildren(...references.filter(ref => ref && typeof ref.name === "string" && ref.name)
    .map(ref => el("li", { class: "set-row", children: [
      el("span", { class: "set-label min-w-0 truncate", text: ref.name }),
      el("button", { class: "btn-ghost rounded-lg px-4 h-9 text-sm shrink-0", text: "Delete",
        attrs: { type: "button", "aria-label": "Delete " + ref.name }, on: { click: () => deleteReference(ref.name) } }),
    ] })));
  if (references.length === 0) setReferenceStatus("No references enrolled.");
}

async function refreshReferences() {
  let payload;
  try {
    payload = await application.listReferences();
  } catch (_err) {
    setReferenceStatus("References unavailable.", true);
    return;
  }
  renderReferences(Array.isArray(payload.references) ? payload.references : []);
}

async function deleteReference(name: string) {
  try {
    await application.deleteReference(name);
    setReferenceStatus("Reference deleted.");
    await refreshReferences();
  } catch (err) {
    setReferenceStatus(errorMessage(err), true);
  }
}

async function enrollReference(event: SubmitEvent) {
  event.preventDefault();
  const file = referenceUi.file.files?.[0];
  if (!referenceUi.name.value || !file) {
    setReferenceStatus("Choose a name and audio file.", true);
    return;
  }
  try {
    await application.createReference(referenceUi.name.value, file);
    referenceUi.form.reset();
    setReferenceStatus("Reference enrolled.");
    await refreshReferences();
  } catch (err) {
    setReferenceStatus(errorMessage(err), true);
  }
}

function loadDevice() {
  if (!device) return;
  device().then(function (operations) {
    deviceOps = operations;
    refreshUsage();
    renderUnindexed();
    renderPackages();
  }, function (err) {
    deviceUi.usage.textContent = errorMessage(err);
  });
}

function showUsage(usage: Awaited<ReturnType<DeviceOperations["usage"]>>) {
  deviceUi.usage.textContent = DL.usageText(usage);
  deviceUi.persistence.textContent = DL.persistenceText(usage.persistence);
  deviceUi.persistBtn.style.visibility =
    usage.persistence === "persistent" || usage.persistence === "unavailable" ? "hidden" : "";
}

function refreshUsage() {
  if (!deviceOps) return;
  deviceOps.usage().then(showUsage, function (err) { deviceUi.usage.textContent = errorMessage(err); });
}

function requestPersistence() {
  if (!deviceOps) return;
  deviceUi.persistBtn.disabled = true;
  deviceOps.usage(true).then(showUsage, function (err) { deviceUi.persistence.textContent = errorMessage(err); })
    .finally(function () { deviceUi.persistBtn.disabled = false; });
}

function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  triggerDownload(url, filename);
  setTimeout(function () { URL.revokeObjectURL(url); }, 0);
}

// Export and import wait for the store to open rather than using deviceOps, so a click or a
// file chosen while this browser's storage is still opening is carried out, not dropped.
function exportBackup() {
  if (!device) return;
  deviceUi.backupStatus.textContent = "Preparing the backup…";
  device().then(function (operations) { return operations.exportBackup(); }).then(function (blob) {
    downloadBlob(blob, DL.backupFilename(new Date()));
    deviceUi.backupStatus.textContent = DL.exportSummary(blob.size);
  }, function (err) {
    deviceUi.backupStatus.textContent = "Export failed: " + errorMessage(err);
  });
}

function importBackup(file: File) {
  if (!device) return;
  deviceUi.backupStatus.textContent = "Importing " + file.name + "…";
  deviceUi.importInput.value = "";
  device().then(function (operations) { return operations.importBackup(file); }).then(function (result) {
    const summary = DL.importSummary(result);
    deviceUi.backupStatus.textContent = summary;
    refreshUsage();
    // An import can add preferences and settings. Reading them again applies them on every
    // surface and gives the next Save the current revision. The form is always redrawn from
    // them, so a later Save cannot write an unsaved edit over an imported value.
    const hadUnsavedEdits = isDirty();
    Promise.all([prefs.reload(), genderPrefs.reloadGlobal()]).then(function () {
      return load();
    }).then(function () {
      if (hadUnsavedEdits) deviceUi.backupStatus.textContent = summary + " " + DL.importReplacedEditsText();
    }, function (err) {
      deviceUi.backupStatus.textContent = summary + " " + DL.importPreferencesUnreadText(errorMessage(err));
    });
  }, function (err) {
    deviceUi.backupStatus.textContent = "Import failed: " + errorMessage(err);
  });
}

function renderUnindexed() {
  const count = deviceOps ? deviceOps.unindexedFiles().length : 0;
  deviceUi.unindexedRow.hidden = count === 0;
  deviceUi.unindexedText.textContent = count ? DL.unindexedText(count) : "";
}

async function downloadUnindexed() {
  if (!deviceOps) return;
  const ids = deviceOps.unindexedFiles();
  try {
    for (const id of ids) {
      const blob = await deviceOps.readUnindexedFile(id);
      const head = new Uint8Array(await blob.slice(0, 16).arrayBuffer());
      downloadBlob(blob, "vocal-analyzer-file-" + id + DL.storedFileExtension(head));
    }
    deviceUi.unindexedStatus.textContent = "Downloaded " + ids.length + " file" + (ids.length === 1 ? "" : "s") + ".";
  } catch (err) {
    deviceUi.unindexedStatus.textContent = "Download failed: " + errorMessage(err);
  }
}

function deleteUnindexed() {
  if (!deviceOps) return;
  const ids = deviceOps.unindexedFiles();
  if (!ids.length || !window.confirm(DL.unindexedDeleteConfirm(ids.length))) return;
  deviceOps.removeUnindexedFiles(ids).then(function () {
    deviceUi.unindexedStatus.textContent = "";
    renderUnindexed();
    refreshUsage();
  }, function (err) {
    deviceUi.unindexedStatus.textContent = "Delete failed: " + errorMessage(err);
  });
}

// A package list read before an install or removal can finish after the render that follows the
// change; only the latest render may draw, or Settings shows the state from before it (#653).
let latestPackagesRender = 0;

function renderPackages() {
  const operations = deviceOps;
  if (!operations) return;
  const release = operations.release;
  const call = ++latestPackagesRender;
  operations.packages.list().then(function (installed) {
    if (call !== latestPackagesRender) return;
    while (deviceUi.packages.firstChild) deviceUi.packages.removeChild(deviceUi.packages.firstChild);
    const changed = function () { renderPackages(); refreshUsage(); };
    const runtime = installed.find(function (item) { return item.id === release.runtimeId; });
    deviceUi.packages.appendChild(el("div", { attrs: { "data-package": release.runtimeId }, children: [
      createPackageControls({ id: release.runtimeId, manifestUrl: release.runtimeManifestUrl,
        expectedManifestSha256: release.runtimeManifestSha256, title: "Analysis runtime",
        installer: operations.packages, onChange: changed }),
      el("p", { class: "set-help", text: DL.runtimeHelp(!runtime ? null
        : runtime instanceof PackageDamagedError ? "damaged" : DL.packageSizes(runtime.manifest).unpacked) }),
      el("nav", { class: "flex items-center gap-4 text-sm mt-2", attrs: { "aria-label": "Analysis runtime source code and licenses" }, children: [
        el("a", { class: "underline underline-offset-2", text: "Source code and licenses", attrs: { href: release.sourcesUrl } }),
        el("a", { class: "underline underline-offset-2", text: "Notices", attrs: { href: release.noticesUrl } }),
      ] }),
    ] }));
    // Other packages are offered for removal only: an earlier release's runtime is not used
    // again, and this release publishes no model packages (speaker similarity is not in the
    // browser version yet).
    installed.filter(function (item) { return item.id !== release.runtimeId; }).forEach(function (item) {
      const manifest = item instanceof PackageDamagedError ? null : item.manifest;
      deviceUi.packages.appendChild(el("div", { attrs: { "data-package": item.id }, children: [
        createPackageControls({ id: item.id, title: DL.packageTitle(item.id, manifest),
          installer: operations.packages, onChange: changed }),
        el("p", { class: "set-help", text: DL.otherPackageHelp(manifest) }),
      ] }));
    });
  }, function (err) {
    if (call !== latestPackagesRender) return;
    deviceUi.packages.textContent = "Installed packages could not be listed: " + errorMessage(err);
  });
}

// Puts `text` in a box as large as the longest of `sizes` at the current width and text size.
function reserveSpace(text: HTMLElement, textClass: string, sizes: string[]) {
  return el("div", { class: "text-reserve", children: [
    ...sizes.map(size => el("div", { class: textClass, attrs: { "data-size": size, "aria-hidden": "true" } })),
    text,
  ] });
}

function settingRow(label: string, help: string, control: HTMLElement) {
  return el("div", { class: "set-row", children: [
    el("div", { class: "min-w-0", children: [
      el("div", { class: "set-label", text: label }),
      el("div", { class: "set-help", text: help }),
    ] }),
    control,
  ] });
}

function buildSeg<T extends string>(options: {value: T; label: string}[], onPick: (value: T) => void) {
  var seg = el("div", { class: "seg" }) as Segment;
  seg._buttons = options.map(function (opt) {
    var btn = el("button", { text: opt.label, attrs: { type: "button", "data-value": opt.value },
      on: { click: function () { onPick(opt.value); } } });
    seg.appendChild(btn);
    return btn;
  });
  return seg;
}

function optionLabel(options: {value: string; label: string}[]) {
  return function (value: string) {
    var match = options.find(function (option) { return option.value === value; });
    return match ? match.label : value;
  };
}

function whisperOptionLabel(value: string) {
  if (value === "auto") return "Auto (fastest available)";
  if (value === "mlx") return "MLX (Apple Silicon)";
  if (value === "faster-whisper") return "faster-whisper";
  return value;
}

function populateOptions(select: HTMLSelectElement, values: string[], labeler?: (value: string) => string) {
  if (!select) return;
  while (select.firstChild) select.removeChild(select.firstChild);
  values.forEach(function (value) {
    select.appendChild(el("option", { text: labeler ? labeler(value) : value, attrs: { value: value } }));
  });
}

// Whether the currently-selected whisper backend (the saved one until the
// user edits — unavailable options are disabled, so a select edit can only
// move to an available one) is unavailable on this host per the capability
// report.
// Drives the persisted-but-unavailable warning without ever rewriting
// state.whisperBackend (we annotate + warn, never silently switch the
// user's saved choice).
function savedBackendUnavailable() {
  return !L.backendAvailability(state.capabilities, state.whisperBackend).available;
}

// Populate the backend <select>, disabling + annotating any option the server
// reports as not installed. Unlike populateOptions this is capability-aware,
// so it lives apart from the plain model list. The saved value stays selected
// even when disabled — the guard is to surface, not overwrite, an
// now-unavailable saved backend.
function populateBackendOptions() {
  var select = ui.whisperBackendSelect;
  if (!select) return;
  while (select.firstChild) select.removeChild(select.firstChild);
  state.supportedWhisperBackends.forEach(function (value) {
    var avail = L.backendAvailability(state.capabilities, value);
    var label = whisperOptionLabel(value);
    // Options can only hold text, so the annotation is appended to the
    // label text via textContent (never innerHTML).
    var text = avail.available ? label : label + " — " + avail.annotation;
    var opt = el("option", { text: text, attrs: { value: value } });
    if (!avail.available) opt.disabled = true;
    // Keep the saved backend visibly selected even if it is disabled, so the
    // guard never silently drops the user's persisted choice.
    if (value === state.whisperBackend) opt.selected = true;
    select.appendChild(opt);
  });
}

// ── render the editable band rows for the current profile ───────────────────
function renderBands() {
  var host = ui.bandsHost;
  while (host.firstChild) host.removeChild(host.firstChild);
  var defs = profileDefaults(state.profileKey);
  var keys = Object.keys(state.bands);
  if (!keys.length) {
    host.appendChild(el("p", { class: "set-help", style: "border-top:1px solid var(--line);padding-top:1.2rem",
      text: "This profile tracks your measurements without a target band. Pick a reference profile to set goals." }));
    return;
  }
  METRICS.forEach(function (metric) {
    if (!state.bands[metric.key]) return;
    host.appendChild(bandRow(metric, defs[metric.key]));
  });
}

function bandRow(metric: typeof METRICS[number], defaultBand: L.Band) {
  var band = state.bands[metric.key];
  var lowInput = el("input", { class: "num", attrs: {
    value: fmt(band.low), inputmode: "decimal", "aria-label": metric.label + " low" },
    on: { change: function (e) { onBandEdit(metric.key, "low", this.value); } } });
  var highInput = el("input", { class: "num", attrs: {
    value: fmt(band.high), inputmode: "decimal", "aria-label": metric.label + " high" },
    on: { change: function (e) { onBandEdit(metric.key, "high", this.value); } } });

  var help = el("div", { class: "set-help", text: metric.help });
  if (metric.vtl) {
    var lo = L.vtlCm(band.high), hi = L.vtlCm(band.low); // higher Hz -> shorter tract
    if (lo != null && hi != null) {
      help.appendChild(el("span", { class: "block mono text-fog2 mt-1",
        text: "≈ " + lo + "–" + hi + " cm vocal tract" }));
    }
  }

  var valid = L.validateBand(band.low, band.high);
  var unit = (L.DOMAINS[metric.key] && L.DOMAINS[metric.key].unit) || "Hz";
  var controls = [
    lowInput, el("span", { class: "to", text: "–" }), highInput,
    el("span", { class: "to", text: unit }),
  ];
  if (defaultBand && !L.bandsEqual(defaultBand, band)) {
    controls.push(el("a", { class: "reset-link ml-1", text: "reset",
      attrs: { href: "#settings", title: "Reset to profile default", role: "button" },
      on: { click: function (e) { e.preventDefault(); resetRow(metric.key); } } }));
  }

  return el("div", { class: "set-row", children: [
    el("div", { class: "min-w-0", children: [
      el("div", { class: "set-label", text: metric.label }),
      help,
      valid.ok ? null : el("div", { class: "text-xs mt-1", style: "color:var(--rust)", text: valid.error }),
    ] }),
    el("div", { class: "flex items-center gap-2.5 shrink-0", children: controls }),
  ] });
}

// Hz bands are whole numbers; the ST band keeps one decimal (3.5 ST must
// not render — or clamp-report — as 4).
function fmt(value: number) {
  if (!Number.isFinite(value)) return "";
  return String(Math.round(value * 10) / 10);
}

// ── interactions ────────────────────────────────────────────────────────────
function onProfileChange(key: string) {
  state.profileKey = key;
  state.profileSelected = true;
  initBands();
  renderBands();
  syncControls();
}

function onBandEdit(metricKey: string, edge: "low" | "high", raw: string) {
  var band = state.bands[metricKey];
  if (!band) return;
  var num = parseFloat(raw);
  var next = { low: band.low, high: band.high };
  next[edge] = num;
  var clamped = L.clampBand(metricKey, next.low, next.high);
  state.bands[metricKey] = clamped;
  renderBands();
  // A finite entry outside the sanity domain is silently rewritten by the
  // clamp — tell the user instead of letting their value change unexplained.
  if (Number.isFinite(num) && clamped[edge] !== num) {
    var unit = (L.DOMAINS[metricKey] && L.DOMAINS[metricKey].unit) || "Hz";
    setStatus("Outside the supported range — capped to " + fmt(clamped[edge]) + " " + unit + ".");
    syncSaveButton();
  } else {
    syncControls();
  }
}

function onPitchEdit(field: "pitch_floor" | "pitch_ceiling", raw: string) {
  state.analysis[field] = parseFloat(raw);
  syncControls();
}

function pitchValid() {
  return L.pitchRangeError(state.analysis.pitch_floor, state.analysis.pitch_ceiling) === null;
}

function resetRow(metricKey: string) {
  var defs = profileDefaults(state.profileKey);
  if (defs[metricKey]) state.bands[metricKey] = { low: defs[metricKey].low, high: defs[metricKey].high };
  renderBands();
  syncControls();
}

// The gender switch persists on click (a role="switch" that only applied on
// a distant Save read as an instant toggle — flip-and-navigate silently
// discarded the change). Optimistic: flip + rebaseline now, revert if the
// write fails. Other pending edits keep the one-save model. Persisting goes
// through genderPrefs.setGlobal, which also resets every page-level
// gender-coding exception — the global switch must visibly apply everywhere.
function toggleGender(value?: boolean | Event) {
  if (state.saving) return;
  var next = typeof value === "boolean" ? value : !state.showClassification;
  state.showClassification = next;
  if (state.configLoadFailed) { syncControls(); return; } // Save is gated off; stay local
  var prevLoaded = state.loadedShowClassification;
  state.loadedShowClassification = next;
  rebaselineGender(next);
  syncControls();
  var write = genderPrefs.setGlobal(next);
  write.then(function () {
    var message = "Gender coding " + (next ? "on" : "off") + " everywhere — saved.";
    if (isDirty()) message += " Other changes still need Save.";
    setStatus(message);
  }).catch(function (err) {
    console.warn("Gender coding save failed", err);
    // Reconcile with the server rather than blindly reverting: a Save
    // racing this toggle re-sends show_classification in its own config
    // PUT, so the pre-toggle value may no longer be what's on disk.
    application.getConfig()
      .catch(function () { return null; })
      .then(function (cfg) {
        var saved = cfg ? cfg.show_classification !== false : prevLoaded;
        state.showClassification = saved;
        state.loadedShowClassification = saved;
        rebaselineGender(saved);
        syncControls();
        setStatus("Couldn't save gender coding — the switch shows the saved value.");
      });
  });
}

// Surgical baseline update for the self-persisting switch: move only the
// saved gender value so flipping it never blesses (or dirties) the other
// pending form edits.
function rebaselineGender(value: boolean) {
  if (state.baseline === null) return;
  try {
    var base = JSON.parse(state.baseline) as {gender: boolean};
    base.gender = value;
    state.baseline = JSON.stringify(base);
  } catch (_err) { /* unparseable baseline — leave it alone */ }
}

function resetDefaults() {
  state.profileKey = state.defaultProfile;
  toggleGender(true);
  state.whisperModel = WHISPER_MODEL_FALLBACK;
  state.whisperBackend = WHISPER_BACKEND_FALLBACK;
  state.analysis = analysisDefaults({});
  state.display = { resonance_unit: "dispersion_hz", default_timeline_zoom: "phrase" };
  state.overrides = {};
  initBands();
  renderBands();
  syncControls();
}

// ── remote access key (client-local, self-persisting) ───────────────────────


function onAuthKeyChange(value: string) {
  if (!authApi) return;
  authApi.setKey(window, value);
  if (!(value && value.trim())) {
    setAuthStatus("Cleared on this device.");
    return;
  }
  // Verify, don't just store: an unconditional "Saved." leaves a wrong key
  // falsely green with no surface anywhere saying so. POST /auth/check is a
  // server-side no-op that the write guard covers like any real write — the
  // fetch wrapper attaches the just-stored key, so a 200 proves this key
  // works and a 401/403 proves it doesn't. On a server with no guard it
  // returns 200 for anything, which reads as "writes accepted" — still true.
  setAuthStatus("Checking the key…");
  application.checkAuth().then(function () {
    setAuthStatus("Key accepted — saved on this device.");
  }).catch(function (error: unknown) {
    const status = error instanceof ApplicationError ? error.status : undefined;
    setAuthStatus(status === 401 || status === 403
      ? "This server refused that key — check it and paste it again."
      : status ? "Saved on this device — couldn't verify it (HTTP " + status + ")."
      : "Saved on this device — couldn't reach the server to verify it.");
  });
}

function setAuthStatus(msg: string) {
  if (ui.authStatus) ui.authStatus.textContent = msg;
}

// Reflect the stored key and whether the server requires one. Failure to read
// /auth (offline, old server) is non-fatal — the field still works.
function loadAuthStatus() {
  if (!authApi || !ui.authKeyInput) return;
  ui.authKeyInput.value = authApi.getKey(window) || "";
  application.authStatus()
    .catch(function () { return null; })
    .then(function (data) {
      if (data && data.required) {
        setAuthStatus(authApi.getKey(window)
          ? "This server requires a key — set on this device."
          : "This server requires a key — paste it to enable saving.");
      } else if (data) {
        setAuthStatus("This server doesn't require a key.");
      }
    });
}

function resetLayouts() {
  prefs.patch({ layout: { home: [], studio: [], practice: [] } }).then(function () {
    setStatus("Layouts reset.");
  }).catch(function (err) {
    console.warn("Layout reset failed", err);
    setStatus("Couldn't reset layouts — try again.");
  });
}

// ── sync controls + save affordance to state ────────────────────────────────
// Disable Save while saving, when the saved profile failed to load (so a
// fallback can't overwrite it), or when the form is unchanged/invalid.
function syncSaveButton() {
  ui.saveBtn.disabled =
    state.saving || state.configLoadFailed || !isDirty() || !bandsValid() || !pitchValid();
}

function syncControls() {
  // profile select
  if (ui.profileSelect.value !== state.profileKey) ui.profileSelect.value = state.profileKey;
  // gender switch
  ui.gender.classList.toggle("on", state.showClassification);
  ui.gender.setAttribute("aria-checked", state.showClassification ? "true" : "false");
  // segmented controls
  syncSeg(ui.unitSeg, state.display.resonance_unit);
  syncSeg(ui.zoomSeg, state.display.default_timeline_zoom);
  if (ui.whisperModelSelect.value !== state.whisperModel) ui.whisperModelSelect.value = state.whisperModel;
  if (ui.whisperBackendSelect.value !== state.whisperBackend) ui.whisperBackendSelect.value = state.whisperBackend;
  syncNumber(ui.pitchFloorInput, state.analysis.pitch_floor);
  syncNumber(ui.pitchCeilingInput, state.analysis.pitch_ceiling);
  var pitchError = L.pitchRangeError(state.analysis.pitch_floor, state.analysis.pitch_ceiling);
  ui.pitchError.textContent = pitchError || "";
  ui.pitchError.hidden = pitchError === null;
  if (ui.formantModeSelect.value !== state.analysis.formant_mode) ui.formantModeSelect.value = state.analysis.formant_mode;
  if (ui.sibilantMethodSelect.value !== state.analysis.sibilant_method) ui.sibilantMethodSelect.value = state.analysis.sibilant_method;
  syncSaveButton();
  // status — skipped while a save is mid-flight or a save() set its own message.
  if (state.saving) return;
  // One save model: edits apply on Save, so the idle copy must not imply
  // auto-save ("All changes saved." next to a disabled Save button read as
  // two competing save models — UX review U6).
  if (state.configLoadFailed) setStatus("Couldn't load your saved profile — reload to edit.");
  else if (!bandsValid()) setStatus("Fix the highlighted band to save.");
  else if (!pitchValid()) setStatus("Fix the pitch range to save.");
  else if (isDirty()) setStatus("Unsaved changes — press Save to apply.");
  else if (state.environment === "http" && savedBackendUnavailable())
    // When even "auto" is unavailable — which (per the fail-open rule in
    // backendAvailability) means every known backend is explicitly reported
    // missing — nothing on this machine can transcribe, so "install it or
    // pick another" (with every option disabled) would mislead regardless of
    // which backend is saved. Say what's actually wrong instead.
    setStatus(!L.backendAvailability(state.capabilities, "auto").available
      ? "No Whisper backend is installed on this machine — transcription is unavailable."
      : "Your saved Whisper backend (" + whisperOptionLabel(state.whisperBackend)
        + ") isn't installed on this machine — install it or pick another.");
  else setStatus("No unsaved changes.");
}

// Leaves an entry the user is still correcting (such as an empty field) as typed.
function syncNumber(input: HTMLInputElement, value: number) {
  if (Number.isFinite(value) && parseFloat(input.value) !== value) input.value = fmt(value);
}

function syncSeg(seg: Segment, value: string) {
  seg._buttons.forEach(function (btn) {
    btn.classList.toggle("on", btn.getAttribute("data-value") === value);
  });
}

function setStatus(msg: string) { ui.status.textContent = msg; }

// ── persist ─────────────────────────────────────────────────────────────────
// The preferences the user changed since the form loaded them, or null when there are none.
function preferencesPatch(): PreferencesPatch | null {
  var saved = bandsFor(state.loadedOverrides);
  var edited: Record<string, L.Band> = {};
  Object.keys(state.bands).forEach(function (m) {
    if (!L.bandsEqual(state.bands[m], saved[m])) edited[m] = state.bands[m];
  });
  var overrides = L.diffOverrides(profileDefaults(state.profileKey), edited);
  var display: Partial<DisplayChoices> = {};
  if (state.display.resonance_unit !== state.loadedDisplay.resonance_unit)
    display.resonance_unit = state.display.resonance_unit;
  if (state.display.default_timeline_zoom !== state.loadedDisplay.default_timeline_zoom)
    display.default_timeline_zoom = state.display.default_timeline_zoom;
  var patch: PreferencesPatch = {};
  if (Object.keys(overrides).length) patch.target_overrides = overrides;
  if (Object.keys(display).length) patch.display = display;
  return Object.keys(patch).length ? patch : null;
}

function adoptSavedPreferences(pr: Preferences) {
  state.overrides = pr.target_overrides || {};
  state.loadedOverrides = state.overrides;
  state.loadedDisplay = displayChoices(pr);
}

// After a write conflict: takes the newer saved value for every band and display choice the
// user has not edited, and keeps the user's edits.
function mergeNewerPreferences(pr: Preferences) {
  var saved = bandsFor(state.loadedOverrides);
  var display = displayChoices(pr);
  var newer = bandsFor(pr.target_overrides || {});
  Object.keys(newer).forEach(function (m) {
    if (!state.bands[m] || L.bandsEqual(state.bands[m], saved[m])) state.bands[m] = newer[m];
  });
  if (state.display.resonance_unit === state.loadedDisplay.resonance_unit)
    state.display.resonance_unit = display.resonance_unit;
  if (state.display.default_timeline_zoom === state.loadedDisplay.default_timeline_zoom)
    state.display.default_timeline_zoom = display.default_timeline_zoom;
  adoptSavedPreferences(pr);
  state.baseline = snapshot(display, newer);
  renderBands();
}

function save() {
  if (state.saving || state.configLoadFailed || !isDirty() || !bandsValid() || !pitchValid()) return;
  state.saving = true;
  setStatus("Saving…");
  ui.saveBtn.disabled = true;
  var prefsPatch = preferencesPatch();
  var configChanged = state.profileSelected || state.profileKey !== state.loadedProfileKey
    || state.showClassification !== state.loadedShowClassification
    || state.whisperModel !== state.loadedWhisperModel
    || state.whisperBackend !== state.loadedWhisperBackend
    || analysisChanged();
  // Persist the validation-prone preferences first (target_overrides can
  // 422), but ALWAYS continue to the config PUT: config.toml and
  // preferences.json are independent stores, and a rejected PATCH must not
  // silently block the profile / gender / whisper write. Each half updates
  // its own saved-state bookkeeping, so a retry only re-sends what failed.
  var prefsSaved = false;
  var prefsError: unknown = null;
  (prefsPatch ? prefs.patch(prefsPatch) : Promise.resolve(null)).then(function (server) {
    if (!server) return;
    prefsSaved = true;
    adoptSavedPreferences(server);
  }, function (err) {
    // prefs.patch here is pessimistic (no optimisticNext), so a rejected
    // PATCH leaves the cache untouched. Record and move on to config.
    prefsError = err;
  }).then(function () {
    if (!configChanged) return null;
    var update: Contracts["ConfigUpdate"] = { ...state.analysis };
    if (state.profileSelected || state.profileKey !== state.loadedProfileKey) update.goal_profile = state.profileKey;
    // The browser build has no transcription, and its config refuses Whisper fields.
    if (state.environment === "http") {
      update.whisper_model = state.whisperModel;
      update.whisper_backend = state.whisperBackend;
    }
    return application.updateConfig(update);
  }).then(function (cfg) {
    return genderPrefs.setGlobal(state.showClassification).then(function () { return cfg; });
  }).then(function (cfg) {
    if (cfg) {
      state.whisperModel = cfg.whisper_model || state.whisperModel;
      state.whisperBackend = cfg.whisper_backend || state.whisperBackend;

    }
    state.loadedProfileKey = state.profileKey;
    state.profileSelected = false;
    state.loadedShowClassification = state.showClassification;
    state.loadedWhisperModel = state.whisperModel;
    state.loadedWhisperBackend = state.whisperBackend;
    state.loadedAnalysis = { ...state.analysis };
    state.saving = false;
    if (prefsError instanceof ApplicationError && prefsError.code === "PREFERENCES_CONFLICT") {
      return prefs.reload().then(function (newer) {
        mergeNewerPreferences(newer);
        syncControls();
        if (isDirty()) setStatus("Preferences changed in another tab. Your edits are kept; press Save to apply them.");
      });
    }
    if (prefsError) {
      // Config landed; the baseline stays put so the form remains dirty and
      // a retry re-sends only the preferences half (configChanged is false
      // now that loaded* moved). An auth refusal points at the key field on
      // this page instead of suggesting a retry that will fail identically.
      console.warn("Settings save failed (preferences)", prefsError);
      var prefsAuthMsg = authApi
        ? authApi.authErrorMessage(prefsError instanceof ApplicationError ? prefsError.status : undefined)
        : null;
      setStatus(prefsAuthMsg
        || "Saved your profile, analysis defaults and transcription, but not your targets/display — try Save again.");
      syncSaveButton();
      return;
    }
    state.baseline = snapshot();
    syncControls(); // not dirty now → "All changes saved."
  }).catch(function (err) {
    console.warn("Settings save failed", err);
    state.saving = false;
    var authMsg = authApi ? authApi.authErrorMessage(err instanceof ApplicationError ? err.status : undefined) : null;
    setStatus(authMsg
      || (prefsSaved
        ? "Saved your targets, but the profile/gender didn't — try Save again."
        : "Couldn't save — try again."));
    syncSaveButton();
  });
}

// ── load + activation ───────────────────────────────────────────────────────
function populateProfileOptions() {
  var sel = ui.profileSelect;
  while (sel.firstChild) sel.removeChild(sel.firstChild);
  state.profiles.forEach(function (p) {
    sel.appendChild(el("option", { text: p.display_name, attrs: { value: p.key } }));
  });
}

function load() {
  var prefsState = prefs.get();
  return Promise.all([
    application.getConfig().catch(() => null),
    application.getProfiles().catch(() => null),
    prefsState ? Promise.resolve(prefsState) : prefs.load(),
    application.getCapabilities(),
  ]).then(function (res) {
    var cfg = res[0], prof = res[1], pr = res[2];
    state.environment = res[3].environment;
    view.querySelectorAll<HTMLElement>("[data-native-settings]").forEach(section => {
      section.hidden = state.environment !== "http";
    });
    view.querySelectorAll<HTMLElement>("[data-browser-settings]").forEach(section => {
      section.hidden = state.environment !== "browser";
    });
    if (state.environment === "browser") loadDevice();
    if (state.environment === "http") refreshReferences();
    if (cfg) {
      state.profileKey = cfg.goal_profile || PROFILE_FALLBACK;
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
      state.configLoadFailed = false;
    } else {
      // Don't render the fallback profile as if it were saved — that would let
      // a Save overwrite real config with defaults. Flag it; syncControls gates
      // Save off and shows a reload prompt.
      state.configLoadFailed = true;
      console.warn("Settings: /config did not load; showing fallback, not your saved profile.");
    }
    populateOptions(ui.whisperModelSelect, state.supportedWhisperModels);
    // Word-gated needs transcription: the browser build has none, and an installed app
    // may lack every Whisper backend. A saved Word-gated default stays selectable.
    var canGate = state.environment === "http"
      && (L.backendAvailability(state.capabilities, "auto").available || state.analysis.sibilant_method === "word_gated");
    populateOptions(ui.sibilantMethodSelect, SIBILANT_METHODS
      .filter(function (m) { return m.value !== "word_gated" || canGate; })
      .map(function (m) { return m.value; }), optionLabel(SIBILANT_METHODS));
    populateBackendOptions();
    if (prof) {
      state.profiles = prof.profiles || [];
      state.defaultProfile = prof.default_profile || PROFILE_FALLBACK;
    }
    if (pr) {
      adoptSavedPreferences(pr);
      state.display = { ...state.loadedDisplay };
    }
    state.loadedProfileKey = state.profileKey;
    state.profileSelected = false;
    state.loadedShowClassification = state.showClassification;
    state.loadedWhisperModel = state.whisperModel;
    state.loadedWhisperBackend = state.whisperBackend;
    state.loadedAnalysis = { ...state.analysis };
    populateProfileOptions();
    initBands();
    state.baseline = snapshot();
    renderBands();
    syncControls();
    if (state.environment === "http") loadAuthStatus();
  }).catch(function (err) {
    // Leaving the pre-load state with a null baseline silently bricked the
    // form: Save stayed disabled (nothing is "dirty" against no baseline)
    // while the status claimed "No unsaved changes". Flag the failure so
    // syncControls shows the reload prompt; the next activate() retries.
    console.warn("Settings load failed", err);
    state.configLoadFailed = true;
    if (state.built) syncControls();
  });
}

function activate() {
  if (!state.built) build();
  load();
}
function isActive() { return (window.location.hash || "").replace(/^#/, "") === "settings"; }
window.addEventListener("hashchange", function () { if (isActive()) activate(); });
if (isActive()) activate();

export const settings = { activate };
