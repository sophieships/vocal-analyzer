/*
 * The top of a Studio reading at #studio/<id> (STUDIO.md, Reading): the title row, the headline
 * about every banded metric, the provenance of the bands with Edit bands, the three hero
 * band-scales with their Explain controls, the Reference ranges switch and the recording-quality
 * notes. On phones the header shows Back to the library with the recording's name. The headline
 * and the status phrases come from the same code as Home's (home-logic.ts, home-channels.ts).
 */
import { openActionSheet } from '../components/action-sheet';
import { bandScale } from '../components/band-scale';
import { iconButton } from '../components/button';
import { explainControl } from '../components/explain-control';
import { openExplainSheet } from '../components/explain-sheet';
import type { HeaderBack } from '../components/header';
import type { Range } from '../components/status-pill';
import { switchControl } from '../components/switch';
import { genderPrefs } from '../gender-prefs';
import { CHANNEL_DISPLAY, channelRead } from '../home-channels';
import * as HL from '../home-logic';
import * as SL from '../settings-logic';
import { el } from '../shared/dom-helpers';
import { evidence } from '../application/catalog.json';
import type { AnalysisReport, DocsLinks } from '../application/generated';
import * as F from '../recordings-format';
import { rowCaption } from './studio-library-logic';
import { metricValue } from './metric-value';
import { parseRoute } from './routes';
import * as L from './studio-logic';
import type { Metric, Ranges, StudioReport } from './types';

/** The open recording as the library names it: "Harbour reading", "15 Oct" and "0:24", and the caption "15 Oct, 0:24". */
export interface Recording { name: string; date: string | null; length: string | null; caption: string }
export interface ReadingHandlers {
  /** The phone header's Back state (shell.setBack), or null to leave it. */
  header(config: HeaderBack | null): void;
  back(): void;
  upload(): void;
  remove(): void;
  reanalyze(): void;
  /** Whether Re-analyze can run: it needs the recording's audio. */
  canReanalyze(): boolean;
}
export interface ReadingInput {
  result: StudioReport;
  recording: Recording | null;
  /** Studio's effective gender coding: the reference ranges and the profile's name show only when on. */
  codingOn: boolean;
  resonanceUnit: string;
  docsLinks: DocsLinks;
}

const HEROES = ['f0', 'formant_dispersion', 'pitch_expressiveness'];
// The report's reference ranges for the metrics that have them; expressiveness has none.
const RANGE_KEYS: Record<string, string> = { pitch: 'pitch', resonance: 'formant_dispersion' };
const REFERENCE_LABELS = ['masculine', 'androgynous', 'feminine'] as const;
const HUES: Record<string, 'pitch' | 'resonance'> = { Pitch: 'pitch', Resonance: 'resonance' };

/** The recording a session or job names, as its library row does: "Harbour reading", "15 Oct, 0:24". */
export function recordingOf(data: {
  label?: string | null; filename?: string | null; timestamp?: string; duration_seconds?: number | null; result?: AnalysisReport | null;
}): Recording {
  const when = { timestamp: data.timestamp, duration_seconds: metricValue(data.result, 'duration_seconds') ?? data.duration_seconds };
  return { name: F.displayName(data), ...F.recordingWhen(when), caption: rowCaption(when, false) };
}

let handlers: ReadingHandlers | null = null;
let backConfig: HeaderBack | null = null;
let shown: Recording | null = null;

function onReading() {
  const route = parseRoute();
  return route.route === 'studio' && route.arg !== null;
}

// The header shows Back only while a reading is the page; another route takes the header back.
function syncHeader() {
  handlers?.header(onReading() ? backConfig : null);
}
window.addEventListener('hashchange', syncHeader);

/** The Explain control for `metric`, opening its sheet with the guide's page and this take's conditions. */
export function metricExplain(metric: Metric, docsLinks: DocsLinks, docsKey = metric.key, conditions: string[] = []) {
  if (!metric.tooltip) return null;
  return explainControl({ metric: metric.label, onPress: opener => openExplainSheet({
    key: metric.key, name: metric.label, explanation: metric.tooltip!, evidence, conditions,
    hue: HUES[L.familyOf(metric)],
    readMore: Object.hasOwn(docsLinks, docsKey) ? docsLinks[docsKey] : null,
  }, opener) });
}

function underlay(ranges: Ranges | undefined, metric: string): Array<Range & { label: string }> | undefined {
  const range = RANGE_KEYS[metric] ? ranges?.[RANGE_KEYS[metric]] : undefined;
  if (!range || !REFERENCE_LABELS.every(label => range[label])) return undefined;
  return REFERENCE_LABELS.map(label => ({ low: range[label].low, high: range[label].high, label }));
}

function heroes(input: ReadingInput) {
  const metrics = (input.result.metrics || []).filter(Boolean);
  return HEROES.map(key => {
    const channel = CHANNEL_DISPLAY[key];
    const metric = L.byKey(metrics, key);
    const raw = metric?.value ?? null;
    const approx = L.lowConfidence(metric);
    const target = channel.target as string;
    const { read, band, reading } = channelRead(key, raw, null, input.result.targets || {}, input.result.near_margins || {},
      input.resonanceUnit, { tolerance: input.result.band_edge_tolerances?.[target], approx });
    const node = bandScale({
      metric: read.metric, size: 'hero', label: channel.label, value: raw, band, reading, unit: channel.unit,
      fallback: { min: channel.min, max: channel.max },
      format: read.unit === 'cm' ? (hz: number) => HL.valueText(SL.vtlCm(hz) ?? 0, 'cm') : undefined,
      underlay: input.codingOn ? underlay(input.result.ranges, read.metric) : undefined,
      explain: metric ? metricExplain(metric, input.docsLinks, key, L.confidenceConditions(metric, metrics)) ?? undefined : undefined,
      lowConfidence: approx,
    });
    return { read, node };
  });
}

function provenance(input: ReadingInput, banded: boolean) {
  const profile = input.result.presented_profile;
  const lead = !banded ? 'No bands yet. '
    : input.codingOn && profile ? 'Bands from your ' + profile.display_name.toLowerCase() + ' profile. '
      : 'Bands from your reference profile. ';
  return el('p', { class: 'va-reading__provenance', attrs: { 'data-block': 'report-profile' }, children: [
    document.createTextNode(lead),
    el('a', { class: 'va-link', attrs: { href: '#settings' }, text: banded ? 'Edit bands' : 'Choose a profile' }),
  ] });
}

function referenceRanges(codingOn: boolean) {
  return el('div', { class: 'va-reading__references', children: [
    switchControl({ label: 'Reference ranges', checked: codingOn,
      onChange: on => genderPrefs.setSurface('studio', on ? 'on' : 'off').then(() => undefined) }),
    codingOn ? el('p', { class: 'va-caption',
      text: 'Reference ranges, shaded light to dark: masculine, androgynous, feminine. An overlay you turned on, not a verdict.' }) : null,
  ] });
}

function qualityNotes(metrics: Metric[]) {
  const notes = L.recordingQualityNotes(metrics);
  return notes.length ? el('div', { class: 'va-reading__quality', attrs: { 'data-block': 'recording_quality' }, children: [
    el('h2', { class: 'va-reading__quality-title', text: 'Recording quality' }),
    el('ul', { children: notes.map(note => el('li', { text: note })) }),
  ] }) : null;
}

// Name, date and length as three pieces: "Harbour reading · 15 Oct · 0:24". Phones hide the name,
// which the header carries, and its separator.
function titleRow(recording: Recording | null) {
  if (!recording) return null;
  const when = [recording.date && el('span', { class: 'va-reading__date', text: recording.date }),
    recording.length && el('span', { class: 'va-reading__length', text: recording.length })].filter(Boolean) as HTMLElement[];
  return el('h1', { class: 'va-reading__title', children: [
    el('span', { class: 'va-reading__name', text: recording.name }),
    when.length ? el('span', { class: 'va-reading__sep', text: ' · ' }) : null,
    when.length ? el('span', { class: 'va-reading__when', children: when.flatMap((piece, i) => (i ? [document.createTextNode(' · '), piece] : [piece])) }) : null,
  ] });
}

/**
 * The open recording's More menu. The phone header's adds Re-analyze while it can run, since the
 * phone's player strip has no Re-analyze button; the desktop Transport card shows that button.
 */
export function openRecordingMenu(opener: HTMLElement, withReanalyze: boolean) {
  const items: Parameters<typeof openActionSheet>[0]['items'] = [
    { label: 'Delete recording', icon: 'trash-2', onSelect: () => handlers?.remove() }];
  if (withReanalyze && handlers?.canReanalyze()) {
    items.unshift({ label: 'Re-analyze', icon: 'rotate-ccw', onSelect: () => handlers?.reanalyze() });
  }
  openActionSheet({ title: shown?.name || 'Recording', caption: shown?.caption, opener, items });
}

function setBack(recording: Recording | null) {
  shown = recording;
  const name = recording?.name || 'Recording';
  backConfig = handlers ? { label: 'Library', title: name, onBack: handlers.back, actions: [
    withPress(iconButton('upload', 'Add recording'), () => handlers?.upload()),
    withPress(iconButton('ellipsis', 'More for ' + name), opener => openRecordingMenu(opener, true)),
  ] } : null;
  syncHeader();
}

function withPress(node: HTMLElement, onPress: (node: HTMLElement) => void) {
  node.addEventListener('click', () => onPress(node));
  return node;
}

/** Renders the top of the reading into `host`, replacing what was there. */
export function renderReading(host: HTMLElement, input: ReadingInput) {
  const items = heroes(input);
  const reads = items.map(item => item.read);
  const headline = HL.headline(reads);
  // A re-render after the switch saved replaces it; the new one takes the focus back.
  const switchFocused = !!document.activeElement?.closest('.va-reading__references');
  host.replaceChildren(el('section', { class: 'va-reading', attrs: { 'data-block': 'reading' }, children: [
    titleRow(input.recording),
    headline ? el('h2', { class: 'va-reading__headline', text: headline }) : null,
    provenance(input, reads.some(read => read.band)),
    el('div', { class: 'va-reading__heroes', children: items.map(item => item.node) }),
    referenceRanges(input.codingOn),
    qualityNotes((input.result.metrics || []).filter(Boolean)),
  ] }));
  host.classList.remove('hidden');
  if (switchFocused) host.querySelector<HTMLElement>('.va-reading__references .va-switch')?.focus();
  setBack(input.recording);
}

export function clearReading(host: HTMLElement | null) {
  host?.replaceChildren();
  host?.classList.add('hidden');
  backConfig = null;
  syncHeader();
}

export function setReadingHandlers(next: ReadingHandlers) { handlers = next; }
