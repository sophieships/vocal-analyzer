// Settings' previews of how the bands read (SETTINGS.md "Targets" and "Display"): "How it reads on
// Home", Home's three standings for the last recording, and the gender-coding preview, the pitch
// and resonance standings with the reference ranges under them and their words. Both are drawn by
// Home's standings module from the bands as edited, so they follow every edit before it is saved.
import type { Contracts } from './application/contracts';
import type { Range } from './components/status-pill';
import { referenceRanges } from './home/headline';
import { standings } from './home/standings';
import * as F from './recordings-format';
import { el } from './shared/dom-helpers';

type Session = Contracts['SessionList']['items'][number];

export interface PreviewInput {
  /** The recordings, newest first. */
  sessions: Session[];
  /** Each metric's band as edited, or null without one (tracking only). */
  bands: Record<'pitch' | 'resonance' | 'expressiveness', Range | null>;
  nearMargins: NonNullable<Contracts['SessionList']['near_margins']>;
  resonanceUnit: string;
  profiles: Contracts['Profiles']['profiles'];
}

function drawn(input: PreviewInput, coding: boolean) {
  const references = referenceRanges(input.profiles);
  return { references, items: standings({
    sessions: input.sessions, targets: input.bands, nearMargins: input.nearMargins,
    resonanceUnit: input.resonanceUnit, underlay: coding ? references : null,
  }) };
}

/** Home's three standings for the last recording, with Home's own gender coding. Desktop only. */
export function homePreview(input: PreviewInput, homeCoding: boolean): HTMLElement {
  const date = input.sessions.length ? F.dateLabel(input.sessions[0].timestamp) : null;
  return el('aside', { class: 'va-card va-settings-home', attrs: { 'aria-label': 'How it reads on Home' }, children: [
    el('h3', { class: 'va-label', text: 'How it reads on Home' }),
    el('p', { class: 'va-caption', text: !input.sessions.length ? 'Your first recording will show here.'
      : 'With your last recording' + (date ? ', ' + date : '') + '.' }),
    el('div', { class: 'va-standings', children: drawn(input, homeCoding).items.map(item => item.node) }),
  ] });
}

/** Pitch and resonance for the last recording, with the reference ranges and their words while coding is on. */
export function codingPreview(input: PreviewInput, coding: boolean): HTMLElement {
  const { references, items } = drawn(input, coding);
  const metrics = items.filter(item => item.read.metric !== 'expressiveness');
  return el('div', { class: 'va-settings-preview', children: [
    el('p', { class: 'va-caption', text: input.sessions.length ? 'Preview, with your last recording' : 'Preview, with no recording yet' }),
    ...metrics.flatMap(item => [item.node, coding ? el('div', { class: 'va-settings-preview__words va-caption',
      children: (references[item.read.metric] || []).map(range => el('span', { text: range.label })) }) : null]),
    el('p', { class: 'va-caption', text: coding
      ? 'Reference ranges — an overlay you turned on, not a verdict.'
      : 'Off: your bands and your numbers only.' }),
  ] });
}
