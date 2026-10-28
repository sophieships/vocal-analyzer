/*
 * The target line on Practice's Idle (PRACTICE.md, Idle; #1084 item 1): "Pitch, your band", the
 * band, and where it comes from, with Edit (Settings) and the Explain control. The profile is
 * named only while Practice's gender coding is on (gender-prefs.ts, surface "practice"); a custom
 * band says so in both states. The bands themselves never derive from a single reading.
 */
import { docs_links as docsLinks, evidence } from '../application/catalog.json';
import { explainControl } from '../components/explain-control';
import { openExplainSheet } from '../components/explain-sheet';
import { el, setText } from '../shared/dom-helpers';
import { METRICS } from '../settings-metrics';

const PROFILE_LABELS: Record<string, string> = {
  feminine_reference: "feminine reference",
  masculine_reference: "masculine reference",
  androgynous_reference: "androgynous reference",
  custom_tracking_only: "tracking-only",
};

export interface TargetLineView {
  /** The goal band, or null when the profile targets no pitch band. */
  band: { low: number; high: number } | null;
  /** False until the targets first load (the line stays "—"). */
  loaded: boolean;
  loadFailed: boolean;
  /** A band saved in Settings in place of the profile's. */
  custom: boolean;
  profileKey?: string;
  /** Practice's gender coding, which decides whether the profile is named. */
  coding: boolean;
}

/** Where the band comes from, in the words the line shows; empty when coding is off and the band is the profile's. */
function provenanceText(view: Pick<TargetLineView, 'custom' | 'profileKey' | 'coding'>) {
  if (view.custom) return "Your custom band";
  if (!view.coding) return "";
  const label = view.profileKey ? PROFILE_LABELS[view.profileKey] : undefined;
  return "from your " + (label ?? "goal") + " profile";
}

/** A pitch band as Practice prints it, e.g. "165–255 Hz". */
export const bandText = (band: { low: number; high: number }) => Math.round(band.low) + '–' + Math.round(band.high) + ' Hz';

/** The goal band's value: "—" until the targets first load, then the band, "Couldn't load" or "Not targeted". */
export function bandValue(view: Pick<TargetLineView, 'band' | 'loaded' | 'loadFailed'>) {
  if (view.band) return bandText(view.band);
  if (!view.loaded && !view.loadFailed) return '—';
  return view.loadFailed ? "Couldn't load" : 'Not targeted';
}

export function targetLine() {
  const pitch = METRICS.find(metric => metric.key === 'pitch')!;
  const label = el('p', { class: 'va-target-line__label', text: 'Pitch, your band' });
  const value = el('p', { class: 'va-target-line__value', text: '—' });
  const source = el('span', { class: 'va-target-line__source' });
  const explain = explainControl({ metric: 'pitch', onPress: opener => openExplainSheet({
    key: pitch.catalogKey, name: pitch.name, hue: 'pitch', explanation: pitch.explanation, evidence,
    readMore: (docsLinks as Record<string, string>)[pitch.catalogKey] ?? null,
  }, opener) });
  // The label shares its row with Explain, so the band has the line's full width and stays on
  // one line at large text sizes.
  const root = el('div', { class: 'va-target-line', children: [
    el('div', { class: 'va-target-line__head', children: [label, explain] }),
    value,
    el('p', { class: 'va-target-line__caption', children: [
      source,
      el('a', { class: 'va-link', text: 'Edit', attrs: { href: '#settings', 'aria-label': 'Edit your pitch band' } }),
    ] }),
  ] });
  return {
    root, value, source,
    render(view: TargetLineView) {
      if (!view.loaded && !view.loadFailed) return;
      setText(label, view.band ? 'Pitch, your band' : 'Pitch');
      setText(value, bandValue(view));
      setText(source, view.band ? provenanceText(view) : '');
    },
  };
}
