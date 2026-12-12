/*
 * Take settings (the 29 Oct Practice frames): the transport's Settings button opens one sheet, a
 * popover over the button from 640 px, with the take's choices: Feedback (Guide, Glance or Blind,
 * with a line on the chosen mode), Show (which gauges free practice draws), the Microphone with its
 * input level, and Your mark (the resonance snapshot's controls) while the resonance gauge shows.
 * The controls are built once and the sheet adopts them on each open, so their state and listeners
 * outlast the sheet. Show and Microphone wait while a take runs; Feedback changes at any time.
 */
import { iconButton } from '../components/button';
import { segmented } from '../components/segmented';
import { openSheet } from '../components/sheet';
import { el } from '../shared/dom-helpers';
import { GAUGE_CHOICES } from './layout-choices';
import { resonanceMarkPanel } from './resonance-snapshot';
import type { PracticeSurface } from './surface';
import type { TakeSettingsSections } from './types';
import { takeBusy } from './take-machine';

// A section: its label, then its control. The Microphone's Select brings its own label.
function section(label: string | null, children: Node[]) {
  return el('section', {
    class: 'va-take-settings__section',
    children: [
      label === null ? null : el('h3', { class: 'va-take-settings__label', text: label }),
      ...children,
    ],
  });
}

function buildSections(surface: PracticeSurface): TakeSettingsSections {
  const { ui } = surface;
  return {
    feedback: section('Feedback', [ui.feedbackControl]),
    show: section('Show', [
      ui.gaugeChoice,
      el('p', {
        class: 'va-caption',
        text: 'Exercises choose what they train; this applies to free practice.',
      }),
    ]),
    microphone: section(null, [surface.microphone.field]),
    mark: section('Your mark', [resonanceMarkPanel]),
  };
}

/** Builds the sheet's controls once: the Feedback group (feedback-fading.ts) and the Show choice. */
export function buildTakeSettings(surface: PracticeSurface, setGauges: (fields: string[]) => void) {
  const { ui } = surface;
  ui.feedbackControl = surface.fading.feedbackControl();
  ui.gaugeChoice = segmented({
    label: 'Show',
    options: GAUGE_CHOICES.map((choice) => ({ value: choice.key, label: choice.label })),
    value: 'pitch',
    onChange: (key) => setGauges(GAUGE_CHOICES.find((choice) => choice.key === key)!.fields),
  });
  ui.takeSettings = buildSections(surface);
}

/** Which sections show and which wait for the take to end; runs on open and whenever the take's state changes. */
export function syncTakeSettings(surface: PracticeSurface) {
  const { state, ui } = surface;
  if (!ui.takeSettings) return;
  const taking = takeBusy(state);
  ui.takeSettings.show.hidden = state.exercise !== '';
  ui.gaugeChoice.querySelectorAll('button').forEach((node) => {
    node.disabled = taking;
  });
  ui.takeSettings.mark.hidden =
    !!state.exercisesById[state.exercise]?.guardrail ||
    !state.gauges.some((gauge) => gauge.def.key === 'formant_dispersion');
  ui.transport.root.toggleAttribute('data-mark', !ui.takeSettings.mark.hidden);
}

export function openTakeSettings(surface: PracticeSurface, opener: HTMLElement) {
  const sections = surface.ui.takeSettings;
  syncTakeSettings(surface);
  const close = iconButton('x', 'Close') as HTMLButtonElement;
  const sheet = openSheet({
    label: 'Take settings',
    opener,
    className: 'va-take-settings',
    content: [
      el('div', {
        class: 'va-take-settings__head',
        children: [el('h2', { class: 'va-sheet__title', text: 'Take settings' }), close],
      }),
      sections.feedback,
      sections.show,
      sections.microphone,
      sections.mark,
    ],
  });
  close.addEventListener('click', () => sheet.close());
}
