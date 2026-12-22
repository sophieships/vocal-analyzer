/*
 * All measurements (STUDIO.md, All measurements): the page the reading's "All measurements" button
 * opens in the reading's place. Each family shows the metrics FAMILIES lists: the banded ones as
 * standing band-scales, the rest as rows of name, Explain control and value. Then the vowel charts
 * and what this recording could not give. The page's Back, the phone header's Back and the
 * browser's Back return to the reading at the scroll position it was left at.
 */
import { icon } from '../components/icons';
import type { HeaderBack } from '../components/header';
import { captureSheetsForNavigation } from '../components/sheet';
import { short_labels } from '../application/catalog.json';
import { el } from '../shared/dom-helpers';
import { channelScale, metricExplain, syncHeader, type ReadingInput } from './reading';
import * as L from './studio-logic';
import type { Metric } from './types';
import { passageSummary } from './passage-vowels';
import * as vowels from './vowel-charts';

export interface MeasurementsInput extends ReadingInput {
  /** Says a part of the page could not be drawn. */
  notice(title: string, caption: string): void;
}

const SHORT_LABELS: Record<string, string> = short_labels;
// The metrics the page shows, in order. Every other metric stays in the saved report and its exports.
const FAMILIES: Record<string, string[]> = {
  Pitch: ['f0', 'pitch_expressiveness', 'pitch_range'],
  Resonance: ['formant_dispersion', 'resonance_scale'],
  'Weight & quality': [
    'hnr_db',
    'cpps_db',
    'voice_quality',
    'voice_quality_perception',
    'speaker_similarity',
  ],
  'Spectral & sibilants': ['sibilant_cog'],
};
// The banded metrics, drawn as standing band-scales at the head of their family.
const SCALED = ['f0', 'pitch_expressiveness', 'formant_dispersion'];
// The history entry the page adds, so the browser's Back closes it.
const HISTORY_KEY = 'vaMeasurements';

// A row: the name with its Explain control and the value on one line. `note` stands in for the
// value of a metric not measured.
function row(metric: Metric, input: ReadingInput, opts: { lead?: boolean; note?: string } = {}) {
  return el('li', {
    class: 'va-measure',
    attrs: opts.lead
      ? { 'data-metric': metric.key, 'data-lead': '' }
      : { 'data-metric': metric.key },
    children: [
      el('span', {
        class: 'va-measure__name',
        children: [
          el('span', { text: SHORT_LABELS[metric.key] }),
          opts.note === undefined ? metricExplain(metric, input.docsLinks) : null,
        ],
      }),
      opts.note === undefined
        ? el('span', { class: 'va-measure__value', text: L.rowValue(metric) })
        : el('span', { class: 'va-measure__note', text: opts.note }),
    ],
  });
}

function scaled(metric: Metric, input: ReadingInput) {
  const label = (unit: string) => SHORT_LABELS[unit === 'cm' ? 'vtl_cm' : metric.key];
  return el('div', {
    class: 'va-measures__scale',
    attrs: { 'data-metric': metric.key },
    children: [channelScale(metric.key, input, 'standing', label).node],
  });
}

function family(name: string, lead: HTMLElement[], rows: HTMLElement[]) {
  return el('section', {
    class: 'va-measures__family',
    attrs: { 'data-family': name, 'aria-label': name },
    children: [
      el('h2', { class: 'va-section', text: name }),
      ...lead,
      rows.length ? el('ul', { class: 'va-measures__list', children: rows }) : null,
    ],
  });
}

function families(input: ReadingInput) {
  const metrics = (input.result.metrics || []).filter(Boolean);
  return Object.entries(FAMILIES).flatMap(([name, keys]) => {
    const scales: HTMLElement[] = [];
    const rows: HTMLElement[] = [];
    for (const key of keys) {
      const metric = L.byKey(metrics, key);
      if (!metric || L.isUnmeasured(metric)) continue;
      if (SCALED.includes(key) && metric.value != null) scales.push(scaled(metric, input));
      else rows.push(row(metric, input, { lead: !scales.length && !rows.length }));
    }
    return scales.length || rows.length ? [family(name, scales, rows)] : [];
  });
}

function vowelFamily(input: MeasurementsInput) {
  let charts: HTMLElement[] = [];
  try {
    charts = vowels.charts(input.result);
  } catch (e) {
    // The page goes on without the charts and says so, so their absence never reads as "no vowel data".
    console.warn('vowel charts failed', e);
    input.notice("Couldn't draw the vowel charts", e instanceof Error ? e.message : String(e));
  }
  const lead = passageSummary(input.result);
  if (charts.length) lead.push(el('div', { class: 'va-measures__charts', children: charts }));
  return lead.length ? family('Vowels', lead, []) : null;
}

function unmeasured(input: ReadingInput) {
  const metrics = (input.result.metrics || []).filter(Boolean).filter(L.isUnmeasured);
  return metrics.length
    ? family(
        'Not measured',
        [],
        metrics.map((m) => row(m, input, { note: m.extras!.unavailable_note! }))
      )
    : null;
}

let open = false;
let readingScroll = 0;
let readingHash = '';
let opener: HTMLElement | null = null;
let header: ((config: HeaderBack | null) => void) | null = null;
let backLabel = 'Reading';

const page = () => document.getElementById('studio-measurements');

/** Draws the page for `input`; while it is open a re-render keeps it open where it is. */
export function renderMeasurements(input: MeasurementsInput) {
  const host = page();
  if (!host) return;
  backLabel = input.recording?.name || 'Reading';
  const back = el('button', {
    class: 'va-btn va-btn--quiet va-measures__back',
    attrs: { type: 'button' },
    on: { click: closeMeasurements },
    children: [icon('chevron-left'), document.createTextNode(backLabel)],
  });
  host.replaceChildren(
    el('div', {
      class: 'va-measures__head',
      children: [
        back,
        el('h1', {
          class: 'va-page',
          attrs: { id: 'measurements-title', tabindex: '-1' },
          text: 'All measurements',
        }),
      ],
    }),
    ...families(input),
    ...[vowelFamily(input), unmeasured(input)].filter((node): node is HTMLElement => node !== null)
  );
}

function show(on: boolean) {
  open = on;
  page()?.toggleAttribute('hidden', !on);
  document.getElementById('dashboard')?.toggleAttribute('data-measurements', on);
}

/** Opens the page in the reading's place, remembering the reading's scroll position. */
export function openMeasurements() {
  if (open || !page()) return;
  readingScroll = window.scrollY;
  readingHash = window.location.hash;
  opener = document.activeElement as HTMLElement | null;
  window.history.pushState({ [HISTORY_KEY]: true }, '');
  show(true);
  header?.({ label: backLabel, title: '', onBack: closeMeasurements });
  window.scrollTo(0, 0);
  document.getElementById('measurements-title')?.focus({ preventScroll: true });
}

/** Back: leaves through the history entry the page added, so the browser's Forward does not reopen a stale page. */
function closeMeasurements() {
  if ((window.history.state as Record<string, unknown> | null)?.[HISTORY_KEY])
    window.history.back();
  else leaveWithSheets();
}

function leaveWithSheets() {
  if (!open) return;
  const close = captureSheetsForNavigation();
  close();
  leave(true);
}

function leave(restore: boolean) {
  if (!open) return;
  show(false);
  syncHeader();
  if (!restore) return;
  window.scrollTo(0, readingScroll);
  if (opener?.isConnected) opener.focus({ preventScroll: true });
}

/** Closes the page without returning to the reading's place, as when another recording opens. */
export function dropMeasurements() {
  leave(false);
}

export function setMeasurementsHeader(next: (config: HeaderBack | null) => void) {
  header = next;
}

window.addEventListener(
  'popstate',
  () => {
    if (
      window.location.hash === readingHash &&
      !(window.history.state as Record<string, unknown> | null)?.[HISTORY_KEY]
    )
      leaveWithSheets();
  },
  { capture: true }
);
window.addEventListener('hashchange', () => leave(false));
