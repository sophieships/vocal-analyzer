// Settings, Display (SETTINGS.md "Display"): how results look: the resonance unit, where the
// timeline opens and the appearance. Every control saves on commit, with its status beside it. The
// Segmented control holds its own state, so the controls are drawn again whenever what they show
// changes: a save, a failed save, the header's theme toggle.
import * as L from './settings-logic';
import { el } from './shared/dom-helpers';
import { saveStatus, type SaveStatus } from './components/save-status';
import { segmented } from './components/segmented';
import type { Preferences } from './prefs';
import { setProfileDisplay } from './settings-profile';
import { settingRow } from './settings-row';
import { loadedValue, patchPreferences, saveChange } from './settings-save';
import { theme, type Appearance } from './theme';

type ResonanceUnit = 'dispersion_hz' | 'vtl_cm';
type TimelineZoom = 'phrase' | 'full';

const state = {
  resonanceUnit: 'dispersion_hz' as ResonanceUnit,
  timelineZoom: 'phrase' as TimelineZoom,
};
const status: Record<string, SaveStatus> = Object.fromEntries(
  ['unit', 'zoom', 'appearance'].map((key) => [key, saveStatus()])
);
const unitHost = el('div', { attrs: { 'data-focus': 'display-unit' } });
const zoomHost = el('div', { attrs: { 'data-focus': 'display-zoom' } });
const appearanceHost = el('div', { attrs: { 'data-focus': 'display-appearance' } });
let onChange = () => {};

/** What Display shows, for the Summary row's sentence and the profile section's bands. */
export function displayState() {
  return { resonanceUnit: state.resonanceUnit };
}

/** The section's content; `refresh` runs after anything it shows changes. */
export function buildDisplaySection(refresh: () => void): Node[] {
  onChange = refresh;
  window.addEventListener('va-theme-change', render);
  render();
  return [
    el('div', {
      class: 'va-card va-settings-display',
      children: [
        settingRow(
          'Resonance unit',
          'The same measurement in two units.',
          unitHost,
          status.unit.root
        ),
        settingRow('Timeline opens at', null, zoomHost, status.zoom.root),
        settingRow('Appearance', null, appearanceHost, status.appearance.root),
      ],
    }),
  ];
}

/** Shows the saved choices from the preferences. */
export function loadDisplay(saved: Preferences) {
  const unit = saved.display?.resonance_unit === 'vtl_cm' ? 'vtl_cm' : 'dispersion_hz';
  if (loadedValue(status.unit, unit)) state.resonanceUnit = unit;
  const zoom = saved.display?.default_timeline_zoom === 'full' ? 'full' : 'phrase';
  if (loadedValue(status.zoom, zoom)) state.timelineZoom = zoom;
  render();
}

function changed() {
  render();
  setProfileDisplay(displayState());
  onChange();
}

// Draws the controls again, keeping focus on the same button of the control that had it.
function render() {
  const active = document.activeElement;
  const box = active?.closest('[data-focus]');
  const key = box?.getAttribute('data-focus');
  const index = box
    ? Array.from(box.querySelectorAll('button')).indexOf(active as HTMLButtonElement)
    : -1;
  unitHost.replaceChildren(
    segmented<ResonanceUnit>({
      label: 'Resonance unit',
      value: state.resonanceUnit,
      onChange: setUnit,
      options: [
        { value: 'dispersion_hz', label: 'Hz' },
        { value: 'vtl_cm', label: 'cm' },
      ],
    })
  );
  zoomHost.replaceChildren(
    segmented<TimelineZoom>({
      label: 'Timeline opens at',
      value: state.timelineZoom,
      onChange: setZoom,
      options: [
        { value: 'phrase', label: 'Phrase' },
        { value: 'full', label: 'Full recording' },
      ],
    })
  );
  appearanceHost.replaceChildren(
    segmented<Appearance>({
      label: 'Appearance',
      value: theme.appearance(),
      onChange: setAppearance,
      options: [
        { value: 'system', label: 'System' },
        { value: 'dark', label: 'Dark' },
        { value: 'light', label: 'Light' },
      ],
    })
  );
  if (key && index >= 0)
    document.querySelector(`[data-focus="${key}"]`)?.querySelectorAll('button')[index]?.focus();
}

function setUnit(unit: ResonanceUnit) {
  void saveChange(status.unit, {
    value: unit,
    read: () => state.resonanceUnit,
    show(value) {
      state.resonanceUnit = value;
      changed();
    },
    save: () => patchPreferences({ display: { resonance_unit: unit } }),
    inEffect: (saved) => 'Resonance still shows in ' + L.resonanceUnitLabel(saved) + '.',
  });
}

function setZoom(zoom: TimelineZoom) {
  void saveChange(status.zoom, {
    value: zoom,
    read: () => state.timelineZoom,
    show(value) {
      state.timelineZoom = value;
      render();
    },
    save: () => patchPreferences({ display: { default_timeline_zoom: zoom } }),
    inEffect: (saved) =>
      'The timeline still opens at ' + (saved === 'full' ? 'the full recording' : 'a phrase') + '.',
  });
}

// Appearance is the header theme toggle's store (theme.ts, this browser's localStorage), so the two
// always agree: each one's change redraws the other through va-theme-change.
function setAppearance(choice: Appearance) {
  void saveChange(status.appearance, {
    value: choice,
    read: () => theme.appearance(),
    // The theme store is what the control shows, so drawing it again shows the saved choice.
    show: render,
    save: () =>
      new Promise<void>((resolve) => {
        theme.setAppearance(choice);
        resolve();
      }),
    inEffect: () => 'The appearance is unchanged.',
  });
}
