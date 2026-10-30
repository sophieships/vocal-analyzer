/*
 * Home's pinned first block, "Headline and standings" (HOME.md): the headline about the latest
 * recording, its source with Customize, the three standings, and the provenance of the bands.
 * Before the first recording it is the first-visit empty state with "Your bands".
 */
import { audioPrivacy } from '../audio-privacy';
import { button } from '../components/button';
import { emptyState } from '../components/empty-state';
import * as HL from '../home-logic';
import * as F from '../recordings-format';
import { el } from '../shared/dom-helpers';
import { deltaLine, standings, type StandingsInput } from './standings';

export interface HeadlineInput extends StandingsInput {
  customize(): void;
}

function customizeButton(input: HeadlineInput) {
  return button({ label: 'Customize', kind: 'quiet', dense: true, onPress: input.customize });
}

function settingsLink(text: string) {
  return el('a', { class: 'va-link', attrs: { href: '#settings' }, text });
}

function firstVisit(input: HeadlineInput, scales: HTMLElement[], banded: boolean): HTMLElement {
  return el('section', { class: 'va-headline', attrs: { 'data-block': 'hero' }, children: [
    emptyState({
      title: 'Start with one short recording.',
      body: 'Read aloud for about 30 seconds. Home will then show where your voice sits against your bands, and each new recording adds to your trend.',
      action: { label: 'Record a reading', onPress: () => { window.location.hash = 'practice'; } },
      note: 'Opens Practice with a passage to read. ' + audioPrivacy(),
    }),
    el('h2', { class: 'va-headline__bands', text: 'Your bands' }),
    el('p', { class: 'va-caption', children: banded
      ? [document.createTextNode("The range you're working toward for each. "), settingsLink('Change profile')]
      : [document.createTextNode('No bands yet. '), settingsLink('Choose a profile')] }),
    banded ? el('div', { class: 'va-standings', children: scales }) : null,
    el('div', { class: 'va-headline__sub', children: [customizeButton(input)] }),
  ] });
}

/** The block, or the first-visit empty state when there is no recording yet. */
export function headlineBlock(input: HeadlineInput): HTMLElement {
  const items = standings(input);
  const reads = items.map(item => item.read);
  const banded = reads.some(read => read.band);
  const latest = input.sessions[0];
  if (!latest) return firstVisit(input, items.map(item => item.node), banded);
  return el('section', { class: 'va-headline', attrs: { 'data-block': 'hero' }, children: [
    el('h1', { class: 'va-headline__title', text: HL.headline(reads) || 'Your latest recording.' }),
    el('div', { class: 'va-headline__sub', children: [
      el('p', { text: 'From ' + F.displayName(latest) + ' on ' + F.dateLabel(latest.timestamp) + '.' }),
      customizeButton(input),
    ] }),
    el('div', { class: 'va-standings', children: items.map(item => item.node) }),
    deltaLine(reads),
    input.sessions.length === 1 ? el('p', { class: 'va-caption', text: 'Direction shows after your next recording.' }) : null,
    banded ? el('div', { class: 'va-provenance', children: [
      el('p', { class: 'va-caption', children: [
        document.createTextNode('Bands from your reference profile. '),
        settingsLink('Change'),
      ] }),
    ] }) : null,
  ] });
}
