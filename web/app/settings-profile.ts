// Settings, "Your profile and bands" (SETTINGS.md "Targets"): the profile radio group and one
// band editor per metric, or, for tracking only, the three measurements on rails without a band.
// Each choice and each band saves on commit, with its status beside it.
import * as L from './settings-logic';
import { el } from './shared/dom-helpers';
import { application } from './application/bootstrap';
import type { Contracts } from './application/contracts';
import { evidence, docs_links as docsLinks } from './application/catalog.json';
import { effectiveBand } from './application/targets';
import { bandReading } from './band-status';
import { bandEditor } from './components/band-editor';
import { bandScale } from './components/band-scale';
import { openExplainSheet } from './components/explain-sheet';
import { radioGroup } from './components/radio-option';
import { saveStatus, type SaveStatus } from './components/save-status';
import type { Range } from './components/status-pill';
import { pendingDeletes } from './pending-deletes';
import type { Preferences } from './prefs';
import { METRICS, RESONANCE_CM_SCALE, type BandMetric } from './settings-metrics';
import { patchPreferences, saveChange } from './settings-save';
import { codingPreview, homePreview, type PreviewInput } from './settings-previews';

type Overrides = NonNullable<Preferences['target_overrides']>;
type Override = Overrides[string];

export interface ProfileInputs {
  profiles: Contracts['Profiles']['profiles'];
  profileKey: string;
  /** False until the user picks a profile; no option is selected until then. */
  chosen: boolean;
  overrides: Overrides;
  /** Gender coding, from show_classification. */
  coding: boolean;
  /** Home's own gender coding, which "How it reads on Home" draws with. */
  homeCoding: boolean;
  resonanceUnit: string;
}

const state = {
  inputs: { profiles: [], profileKey: '', chosen: false, overrides: {}, coding: false, homeCoding: false, resonanceUnit: 'dispersion_hz' } as ProfileInputs,
  /** The recordings, newest first, without any waiting on an undo bar to be deleted. */
  sessions: [] as Contracts['SessionList']['items'],
  /** The last recording's headline values by catalog key, or null without one. */
  last: null as Record<string, number | null | undefined> | null,
  margins: {} as NonNullable<Contracts['SessionList']['near_margins']>,
};
const profileStatus = saveStatus();
const bandStatuses = new Map<string, SaveStatus>(METRICS.map(metric => [metric.key, saveStatus()]));
const profileHost = el('div', { class: 'va-settings-profile__choices' });
const bandsHost = el('div', { class: 'va-settings-profile__bands' });
const homeHost = el('div', { class: 'va-settings-profile__home' });
/** Where Display shows the gender-coding preview; drawn with the bands so it follows their edits. */
export const codingPreviewHost = el('div');

export function buildProfileSection(): HTMLElement {
  return el('section', { class: 'va-settings-profile', attrs: { 'aria-labelledby': 'settings-profile-title' }, children: [
    el('div', { class: 'va-settings__section-head', children: [
      el('h2', { class: 'va-section', text: 'Your profile and bands', attrs: { id: 'settings-profile-title' } }),
      profileStatus.root,
    ] }),
    el('div', { class: 'va-card va-settings-profile__card', children: [
      profileHost,
      el('p', { class: 'va-caption', text: 'A reference profile describes voices listeners tend to hear that way, not you.' }),
    ] }),
    el('div', { class: 'va-settings-profile__columns', children: [bandsHost, homeHost] }),
  ] });
}

/** Shows the saved profile and bands, and reads the last recording for the editors' dots. */
export function loadProfileSection(inputs: ProfileInputs): Promise<void> {
  state.inputs = { ...inputs, overrides: { ...inputs.overrides } };
  renderProfiles();
  renderBands();
  return application.listSessions().then((payload) => {
    state.sessions = (payload.items || []).filter(item => !pendingDeletes.isPending('session:' + item.id));
    const latest = state.sessions[0];
    state.last = latest && latest.headlines ? latest.headlines : null;
    state.margins = payload.near_margins || {};
  }, (error: unknown) => {
    console.warn('Settings: the last recording could not be read; the band editors show no dot.', error);
    state.sessions = [];
    state.last = null;
  }).then(renderBands);
}

/** Redraws the bands and previews after gender coding or the resonance unit changed. */
export function setProfileDisplay(display: { coding: boolean; homeCoding: boolean; resonanceUnit: string }) {
  Object.assign(state.inputs, display);
  renderBands();
}

const profileByKey = (key: string) => state.inputs.profiles.find(profile => profile.key === key) || null;
const defaults = (): Record<string, Range> => ({ ...(profileByKey(state.inputs.profileKey)?.target_bands || {}) }) as Record<string, Range>;
const bandOf = (metric: string): Range => effectiveBand(defaults()[metric], state.inputs.overrides[metric]);
const resetKey = (metric: string) => 'band-reset:' + metric;
// How many band edits each metric has had, so a reset can tell that an edit has replaced it.
const bandEdits = new Map<string, number>();
const editsOf = (metric: string) => bandEdits.get(metric) ?? 0;
const cm = (metric: BandMetric) => metric.key === 'resonance' && state.inputs.resonanceUnit === 'vtl_cm';
const unitOf = (metric: BandMetric) => (cm(metric) ? 'cm' : metric.key === 'expressiveness' ? 'ST' : 'Hz');
const stepOf = (metric: BandMetric) => (cm(metric) ? 0.1 : L.DOMAINS[metric.key].step);
const round = (value: number, step: number) => Number(value.toFixed(step < 1 ? 1 : 0));

function shownValue(metric: BandMetric, value: number) {
  return cm(metric) ? round(L.vtlCm(value) ?? Number.NaN, 0.1) : value;
}
function shownBand(metric: BandMetric, band: Range): Range {
  if (!cm(metric)) return band;
  const length = L.resonanceBand(band, 'vtl_cm')!;
  return { low: round(length.low, 0.1), high: round(length.high, 0.1) };
}
function storedBand(metric: BandMetric, band: Range): Range {
  if (!cm(metric)) return band;
  return { low: Math.round(L.dispersionHz(band.high)), high: Math.round(L.dispersionHz(band.low)) };
}
function bandText(metric: BandMetric, band: Range) {
  const shown = shownBand(metric, band);
  return shown.low + '–' + shown.high + ' ' + unitOf(metric);
}

function setOverride(metric: string, value: Override | null | undefined) {
  if (value == null) delete state.inputs.overrides[metric];
  else state.inputs.overrides[metric] = value;
}

function renderProfiles() {
  const hadFocus = profileHost.contains(document.activeElement);
  profileHost.replaceChildren(radioGroup({
    label: 'Profile', rows: true, value: state.inputs.chosen ? state.inputs.profileKey : '', onChange: chooseProfile,
    options: state.inputs.profiles.map((profile) => {
      const pitch = profile.target_bands.pitch;
      return { value: profile.key, label: profile.display_name,
        caption: pitch ? `Pitch band ${pitch.low}–${pitch.high} Hz to start.` : 'No bands, just your numbers over time.' };
    }),
  }));
  if (hadFocus) profileHost.querySelector<HTMLElement>('[aria-checked="true"]')?.focus();
}

function chooseProfile(key: string) {
  const previous = { profileKey: state.inputs.profileKey, chosen: state.inputs.chosen };
  void saveChange(profileStatus, {
    apply() { Object.assign(state.inputs, { profileKey: key, chosen: true }); renderProfiles(); renderBands(); },
    save: () => application.updateConfig({ goal_profile: key }),
    revert() { Object.assign(state.inputs, previous); renderProfiles(); renderBands(); },
    inEffect: () => previous.chosen ? 'Your profile is still ' + (profileByKey(previous.profileKey)?.display_name || previous.profileKey) + '.'
      : 'You have not picked a profile yet.',
  });
}

function renderBands() {
  const focused = document.activeElement?.getAttribute('data-focus');
  const bands = defaults();
  const metrics = METRICS.filter(metric => bands[metric.key]);
  bandsHost.replaceChildren(...(metrics.length ? metrics.map(editorFor) : trackingOnly()));
  if (focused) bandsHost.querySelector<HTMLElement>(`[data-focus="${focused}"]`)?.focus();
  renderPreviews(metrics.length > 0);
}

// Tracking only draws its three rails in place of the editors, which is already how Home reads.
function renderPreviews(banded: boolean) {
  const input: PreviewInput = {
    sessions: state.sessions, nearMargins: state.margins, resonanceUnit: state.inputs.resonanceUnit, profiles: state.inputs.profiles,
    bands: { pitch: banded ? bandOf('pitch') : null, resonance: banded ? bandOf('resonance') : null, expressiveness: banded ? bandOf('expressiveness') : null },
  };
  homeHost.replaceChildren(...(banded ? [homePreview(input, state.inputs.homeCoding)] : []));
  codingPreviewHost.replaceChildren(codingPreview(input, state.inputs.coding));
}

function lastValue(metric: BandMetric) {
  const value = state.last?.[metric.catalogKey];
  return typeof value === 'number' && Number.isFinite(value) ? shownValue(metric, value) : null;
}

function editorFor(metric: BandMetric): HTMLElement {
  const profile = profileByKey(state.inputs.profileKey)!;
  const band = bandOf(metric.key);
  const reference = defaults()[metric.key];
  const custom = !L.bandsEqual(band, reference);
  const unit = unitOf(metric);
  const shown = shownBand(metric, band);
  const value = lastValue(metric);
  const reading = value === null ? null : bandReading(metric.key, value, shown, unit, { marginSt: state.margins[metric.key] });
  const scale = cm(metric) ? RESONANCE_CM_SCALE : metric.scale;
  const allowed = cm(metric) ? shownBand(metric, { low: L.DOMAINS.resonance.min, high: L.DOMAINS.resonance.max }) : { low: L.DOMAINS[metric.key].min, high: L.DOMAINS[metric.key].max };
  const from = state.inputs.coding ? `your ${profile.display_name.toLowerCase()} profile` : 'your reference profile';
  const resetting = pendingDeletes.isPending(resetKey(metric.key));
  return bandEditor({
    metric: metric.key, name: metric.name, detail: metric.detail, unit, scale, step: stepOf(metric), band: shown,
    limits: { min: Math.max(scale.min, allowed.low), max: Math.min(scale.max, allowed.high) },
    reference: custom ? shownBand(metric, reference) : null,
    last: value === null || !reading ? null : {
      value, reading, sentence: `Your last recording, ${round(value, stepOf(metric))} ${unit}, sits ${reading.text}.`,
    },
    caption: custom ? `Custom, from ${from}.` : `From ${from}.`,
    note: L.narrowBandNote(metric.key, band.low, band.high),
    validate: (next) => {
      const stored = storedBand(metric, next);
      return L.bandError(metric.key, stored.low, stored.high) ? `Not saved: your band is still ${bandText(metric, band)}` : null;
    },
    onCommit: (next) => saveBand(metric, storedBand(metric, next)),
    onExplain: (opener) => openExplainSheet({
      key: metric.catalogKey, name: metric.name, hue: metric.key, explanation: metric.explanation, evidence,
      readMore: (docsLinks as Record<string, string>)[metric.catalogKey] ?? null,
    }, opener),
    reset: resetting ? { label: 'Undo reset', onPress: () => pendingDeletes.undo() }
      : custom ? { label: 'Reset to profile', onPress: () => resetBand(metric) } : null,
    status: bandStatuses.get(metric.key)!.root,
  });
}

function saveBand(metric: BandMetric, band: Range) {
  bandEdits.set(metric.key, editsOf(metric.key) + 1);
  // A reset still waiting on its undo bar is sent first and this edit goes out once it settles,
  // so the reset cannot land over the edit. The edit then owns the band's display and status.
  const resetSent = pendingDeletes.isPending(resetKey(metric.key)) ? pendingDeletes.flush() : Promise.resolve();
  const previous = state.inputs.overrides[metric.key];
  const was = bandOf(metric.key);
  const patch = L.diffOverrides(defaults(), { [metric.key]: band }, state.inputs.overrides);
  void saveChange(bandStatuses.get(metric.key)!, {
    apply() { setOverride(metric.key, patch[metric.key]); renderBands(); },
    save: () => resetSent
      .then(() => patchPreferences({ target_overrides: patch }))
      .then(server => setOverride(metric.key, server.target_overrides?.[metric.key])),
    revert() { setOverride(metric.key, previous); renderBands(); },
    inEffect: () => `Your band is still ${bandText(metric, was)}.`,
  });
}

// Reset to profile acts at once with the undo bar, and is saved when the bar ends.
function resetBand(metric: BandMetric) {
  const status = bandStatuses.get(metric.key)!;
  const previous = state.inputs.overrides[metric.key];
  const was = bandOf(metric.key);
  const patch = L.diffOverrides(defaults(), { [metric.key]: defaults()[metric.key] }, state.inputs.overrides);
  // An edit made while the bar is up sends the reset early and takes over the band.
  const edits = editsOf(metric.key);
  const current = () => editsOf(metric.key) === edits;
  pendingDeletes.defer({
    keys: [resetKey(metric.key)], label: metric.name.toLowerCase() + ' band',
    undoMessage: `Reset your ${metric.name.toLowerCase()} band; it was ${bandText(metric, was)}`,
    hide() { setOverride(metric.key, patch[metric.key]); renderBands(); },
    commit() {
      status.saving();
      return patchPreferences({ target_overrides: patch }).then((server) => {
        if (current()) setOverride(metric.key, server.target_overrides?.[metric.key]);
      });
    },
    restore() { if (current()) { setOverride(metric.key, previous); renderBands(); } },
    committed() { if (current()) { status.saved(); renderBands(); } },
    failed(error) {
      console.warn('Settings: the band reset did not save', error);
      if (current()) status.failed(`Your band is still ${bandText(metric, was)}.`, () => resetBand(metric));
    },
  });
}

function trackingOnly(): HTMLElement[] {
  return [
    el('p', { class: 'va-body', text: state.inputs.chosen
      ? 'Tracking only has no bands, so there is nothing to edit. Your three measurements show without one.'
      : 'Pick a profile above to set your bands. Until then your three measurements show without one.' }),
    ...METRICS.map((metric) => {
      const value = lastValue(metric);
      const unit = unitOf(metric);
      return bandScale({
        metric: metric.key, size: 'standing', label: metric.name, value, band: null, unit,
        reading: bandReading(metric.key, value, null, unit, { noBand: 'No band' }),
        fallback: cm(metric) ? RESONANCE_CM_SCALE : metric.scale,
        format: v => round(v, stepOf(metric)) + ' ' + unit,
      });
    }),
  ];
}
