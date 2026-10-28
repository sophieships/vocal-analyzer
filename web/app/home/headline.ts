/*
 * Home's pinned first block, "Headline and standings" (HOME.md): the headline about the latest
 * recording, its source with Customize, the three standings, and the provenance of the bands
 * with the Reference ranges switch. Before the first recording it is the first-visit empty state
 * with "Your bands". Every string that names the profile has a variant for Home's gender coding
 * off, because coding is a display preference applied here in the browser.
 */
import { application } from '../application/bootstrap';
import type { Contracts } from '../application/contracts';
import { audioPrivacy } from '../audio-privacy';
import { button } from '../components/button';
import { emptyState } from '../components/empty-state';
import type { Range } from '../components/status-pill';
import { switchControl } from '../components/switch';
import { genderPrefs } from '../gender-prefs';
import * as HL from '../home-logic';
import * as F from '../recordings-format';
import { el } from '../shared/dom-helpers';
import { deltaLine, standings, type StandingsInput } from './standings';

/** The goal profile's name and the reference ranges the band-scales may draw under the rail. */
export interface ProfileInfo { name: string | null; references: Record<string, Array<Range & { label: string }>> }
export interface HeadlineInput extends StandingsInput {
  profile: ProfileInfo | null;
  /** Home's effective gender coding: the reference ranges and the profile's name show only when on. */
  codingOn: boolean;
  customize(): void;
}

const REFERENCE_METRICS = ['pitch', 'resonance'];

/** The reference profiles' pitch and resonance ranges, low to high, for the band-scales' underlay. */
export function referenceRanges(profiles: Contracts['Profiles']['profiles']): ProfileInfo['references'] {
  const references: ProfileInfo['references'] = {};
  for (const metric of REFERENCE_METRICS) {
    references[metric] = profiles.flatMap(profile => {
      const band = profile.target_bands[metric], label = profile.target_labels[metric];
      return band && label ? [{ low: band.low, high: band.high, label }] : [];
    }).sort((a, b) => a.low - b.low);
  }
  return references;
}

/** Reads the goal profile's name and the reference profiles' pitch and resonance ranges. */
export function loadProfileInfo(): Promise<ProfileInfo> {
  return Promise.all([application.getConfig(), application.getProfiles(), genderPrefs.ready()])
    .then(([config, list]) => {
      const goal = list.profiles.find(profile => profile.key === config.goal_profile);
      return { name: goal ? goal.display_name.toLowerCase() : null, references: referenceRanges(list.profiles) };
    });
}

function setReferences(on: boolean) {
  return genderPrefs.setSurface('home', on ? 'on' : 'off').then(() => undefined);
}

/** The Reference ranges switch: beside the provenance on desktop, at the foot of the page on phone. */
export function referencesSwitch(codingOn: boolean, place: 'row' | 'foot'): HTMLElement {
  const row = switchControl({ label: place === 'row' ? 'Reference ranges' : 'Reference ranges on Home', checked: codingOn, onChange: setReferences });
  row.classList.add('va-references--' + place);
  return row;
}

function profileText(input: HeadlineInput, lead: string) {
  return input.codingOn && input.profile?.name ? lead + ', from your ' + input.profile.name + ' profile.' : lead + '.';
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
      ? [document.createTextNode(profileText(input, "The range you're working toward for each") + ' '), settingsLink('Change profile')]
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
    el('div', { class: 'va-provenance', children: [
      banded ? el('p', { class: 'va-caption', children: [
        document.createTextNode(input.codingOn && input.profile?.name
          ? 'Bands from your ' + input.profile.name + ' profile. ' : 'Bands from your reference profile. '),
        settingsLink('Change'),
        input.codingOn ? document.createTextNode(' The grey steps are reference ranges — an overlay you turned on, not a verdict.') : null,
      ] }) : null,
      referencesSwitch(input.codingOn, 'row'),
    ] }),
  ] });
}
