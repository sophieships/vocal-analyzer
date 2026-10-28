// Settings, Display (SETTINGS.md "Display"): how results look. Gender coding is a default with a
// preview, and Home, Studio and Practice each follow it or keep their own setting; the resonance
// unit, where the timeline opens and the appearance follow. Every control saves on commit, with
// its status beside it. The Switch and Segmented control hold their own state, so the controls are
// drawn again whenever what they show changes: a save, a failed save, a page's own switch, the
// header's theme toggle.
import * as L from './settings-logic';
import { el } from './shared/dom-helpers';
import { button } from './components/button';
import { saveStatus, type SaveStatus } from './components/save-status';
import { segmented } from './components/segmented';
import { switchControl } from './components/switch';
import { genderPrefs, resolve, type GenderMode } from './gender-prefs';
import type { Preferences } from './prefs';
import { codingPreviewHost, setProfileDisplay } from './settings-profile';
import { settingRow } from './settings-row';
import { patchPreferences, saveChange } from './settings-save';
import { theme, type Appearance } from './theme';

type ResonanceUnit = 'dispersion_hz' | 'vtl_cm';
type TimelineZoom = 'phrase' | 'full';
const PAGES = [{ key: 'home', name: 'Home' }, { key: 'studio', name: 'Studio' }, { key: 'practice', name: 'Practice' }];

const state = { coding: true, resonanceUnit: 'dispersion_hz' as ResonanceUnit, timelineZoom: 'phrase' as TimelineZoom };
const status: Record<string, SaveStatus> = Object.fromEntries(
  ['gender', 'unit', 'zoom', 'appearance', ...PAGES.map(page => page.key)].map(key => [key, saveStatus()]));
const codingHost = el('div');
const pagesHost = el('div', { class: 'va-settings-display__pages' });
const unitHost = el('div', { attrs: { 'data-focus': 'display-unit' } });
const zoomHost = el('div', { attrs: { 'data-focus': 'display-zoom' } });
const appearanceHost = el('div', { attrs: { 'data-focus': 'display-appearance' } });
let onChange = () => {};

const pageMode = (page: string): GenderMode => genderPrefs.overrideMode(page);
const pageOn = (page: string) => resolve(pageMode(page), state.coding) === true;

/** What Display shows, for the Summary row's sentence and the profile section's bands. */
export function displayState() {
  return {
    coding: state.coding, homeCoding: pageOn('home'), resonanceUnit: state.resonanceUnit,
    pages: Object.fromEntries(PAGES.map(page => [page.key, pageMode(page.key)])),
  };
}

/** The section's content; `refresh` runs after anything it shows changes. */
export function buildDisplaySection(refresh: () => void): Node[] {
  onChange = refresh;
  genderPrefs.subscribe(changed);
  window.addEventListener('va-theme-change', render);
  render();
  return [
    el('p', { class: 'va-caption', text: 'How results look. None of these change a measurement or your bands.' }),
    el('div', { class: 'va-card va-settings-display', children: [
      codingHost,
      codingPreviewHost,
      el('div', { class: 'va-settings-display__head', children: [
        el('h3', { class: 'va-label', text: 'On each page' }),
        el('p', { class: 'va-caption', text: 'Home and Studio have this switch beside their readings; here you can set all three.' }),
      ] }),
      pagesHost,
    ] }),
    el('div', { class: 'va-card va-settings-display', children: [
      settingRow('Resonance unit', 'Both show the same measurement, where more hertz, or fewer centimetres, sounds brighter.', unitHost, status.unit.root),
      settingRow('Timeline opens at', "How much of a recording Studio's timeline shows first.", zoomHost, status.zoom.root),
      settingRow('Appearance', "System follows your device's light or dark setting.", appearanceHost, status.appearance.root),
    ] }),
  ];
}

/** Shows the saved choices: gender coding from show_classification, the rest from the preferences. */
export function loadDisplay(coding: boolean, saved: Preferences) {
  state.coding = coding;
  state.resonanceUnit = saved.display?.resonance_unit === 'vtl_cm' ? 'vtl_cm' : 'dispersion_hz';
  state.timelineZoom = saved.display?.default_timeline_zoom === 'full' ? 'full' : 'phrase';
  render();
}

function changed() {
  render();
  const shown = displayState();
  setProfileDisplay({ coding: shown.coding, homeCoding: shown.homeCoding, resonanceUnit: shown.resonanceUnit });
  onChange();
}

// Draws the controls again, keeping focus on the same button of the control that had it.
function render() {
  const active = document.activeElement;
  const box = active?.closest('[data-focus]');
  const key = box?.getAttribute('data-focus');
  const index = box ? Array.from(box.querySelectorAll('button')).indexOf(active as HTMLButtonElement) : -1;
  codingHost.replaceChildren(el('div', { attrs: { 'data-focus': 'display-gender' }, children: [settingRow(null,
    'Draws the typical ranges for voices heard as masculine, androgynous and feminine faintly under your bands, to compare against, never as a verdict.',
    switchControl({ label: 'Gender coding', checked: state.coding, onChange: setCoding, status: status.gender.root }))] }));
  pagesHost.replaceChildren(...PAGES.map(pageRow));
  unitHost.replaceChildren(segmented<ResonanceUnit>({ label: 'Resonance unit', value: state.resonanceUnit, onChange: setUnit,
    options: [{ value: 'dispersion_hz', label: 'Hz' }, { value: 'vtl_cm', label: 'cm' }] }));
  zoomHost.replaceChildren(segmented<TimelineZoom>({ label: 'Timeline opens at', value: state.timelineZoom, onChange: setZoom,
    options: [{ value: 'phrase', label: 'Phrase' }, { value: 'full', label: 'Full recording' }] }));
  appearanceHost.replaceChildren(segmented<Appearance>({ label: 'Appearance', value: theme.appearance(), onChange: setAppearance,
    options: [{ value: 'system', label: 'System' }, { value: 'dark', label: 'Dark' }, { value: 'light', label: 'Light' }] }));
  if (key && index >= 0) document.querySelector(`[data-focus="${key}"]`)?.querySelectorAll('button')[index]?.focus();
}

// A page follows the switch above until it is set on its own; one that differs offers to follow again.
function pageRow(page: { key: string; name: string }): HTMLElement {
  const mode = pageMode(page.key);
  const on = pageOn(page.key);
  const differs = mode !== 'inherit' && on !== state.coding;
  return el('div', { class: 'va-setting va-setting--stacked', attrs: { 'data-focus': 'display-' + page.key }, children: [
    switchControl({ label: page.name, checked: on, status: status[page.key].root, onChange: next => setPage(page, next ? 'on' : 'off') }),
    el('div', { class: 'va-settings-display__follow', children: [
      el('p', { class: 'va-caption', text: mode === 'inherit' ? 'Follows the setting above.' : (on ? 'On' : 'Off') + ', set for this page.' }),
      differs ? button({ label: 'Follow the setting above', kind: 'quiet', dense: true, onPress: () => setPage(page, 'inherit') }) : null,
    ] }),
  ] });
}

function setPage(page: { key: string; name: string }, mode: GenderMode) {
  const was = pageMode(page.key);
  // The preferences store shows the change at once and puts it back if it fails; both redraw
  // through the subscription.
  return saveChange(status[page.key], {
    apply() {},
    save: () => genderPrefs.setSurface(page.key, mode),
    revert() {},
    inEffect: () => page.name + (was === 'inherit' ? ' still follows the setting above.' : ' is still ' + was + ' for this page.'),
  });
}

function setCoding(on: boolean) {
  return saveChange(status.gender, {
    apply() { state.coding = on; changed(); },
    save: () => genderPrefs.setGlobal(on),
    revert() { state.coding = !on; changed(); },
    inEffect: () => 'Gender coding is still ' + (on ? 'off' : 'on') + '.',
  });
}

function setUnit(unit: ResonanceUnit) {
  const was = state.resonanceUnit;
  void saveChange(status.unit, {
    apply() { state.resonanceUnit = unit; changed(); },
    save: () => patchPreferences({ display: { resonance_unit: unit } }),
    revert() { state.resonanceUnit = was; changed(); },
    inEffect: () => 'Resonance still shows in ' + L.resonanceUnitLabel(was) + '.',
  });
}

function setZoom(zoom: TimelineZoom) {
  const was = state.timelineZoom;
  void saveChange(status.zoom, {
    apply() { state.timelineZoom = zoom; render(); },
    save: () => patchPreferences({ display: { default_timeline_zoom: zoom } }),
    revert() { state.timelineZoom = was; render(); },
    inEffect: () => 'The timeline still opens at ' + (was === 'full' ? 'the full recording' : 'a phrase') + '.',
  });
}

// Appearance is the header theme toggle's store (theme.ts, this browser's localStorage), so the two
// always agree: each one's change redraws the other through va-theme-change.
function setAppearance(choice: Appearance) {
  void saveChange(status.appearance, {
    apply() {},
    save: async () => { theme.setAppearance(choice); },
    revert: render,
    inEffect: () => 'The appearance is unchanged.',
  });
}
