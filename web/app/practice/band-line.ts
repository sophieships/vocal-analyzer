/*
 * The pitch gauge's band line (PRACTICE.md, Idle; #1084 item 1): "Your band 165–255 Hz" with
 * Edit (Settings) at rest; while a take waits for a voice it shows without Edit. A custom band
 * says so. The bands themselves never derive from a single reading.
 */
import { el, setText } from '../shared/dom-helpers';

export interface BandLineView {
  /** The goal band, or null when the profile targets no pitch band. */
  band: { low: number; high: number } | null;
  /** False until the targets first load (the line stays "—"). */
  loaded: boolean;
  loadFailed: boolean;
  /** A band saved in Settings in place of the profile's. */
  custom: boolean;
}

/** A pitch band as Practice prints it, e.g. "165–255 Hz". */
export const bandText = (band: { low: number; high: number }) =>
  Math.round(band.low) + '–' + Math.round(band.high) + ' Hz';

/** The goal band's value: "—" until the targets first load, then the band, "Couldn't load" or "No band". */
export function bandValue(view: Pick<BandLineView, 'band' | 'loaded' | 'loadFailed'>) {
  if (view.band) return bandText(view.band);
  if (!view.loaded && !view.loadFailed) return '—';
  return view.loadFailed ? "Couldn't load" : 'No band';
}

/** The line as a live-gauge note: it shows at rest and while armed (data-when). */
export function bandLine() {
  const label = el('span', { class: 'va-band-line__label', text: 'Your band' });
  const value = el('span', { class: 'va-band-line__value', text: '—' });
  const root = el('p', {
    class: 'va-band-line lg-note',
    attrs: { 'data-when': 'idle armed' },
    children: [
      label,
      value,
      el('a', {
        class: 'va-link va-band-line__edit',
        text: 'Edit',
        attrs: { href: '#settings', 'aria-label': 'Edit your pitch band' },
      }),
    ],
  });
  return {
    root,
    label,
    value,
    render(view: BandLineView) {
      if (!view.loaded && !view.loadFailed) return;
      label.hidden = !view.band;
      setText(label, view.custom ? 'Your custom band' : 'Your band');
      setText(value, bandValue(view));
    },
  };
}
