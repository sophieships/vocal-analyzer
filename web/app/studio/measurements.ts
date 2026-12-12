/*
 * All measurements (STUDIO.md, All measurements): the page the reading's "All measurements" button
 * opens in the reading's place. Each family leads with its canonical number
 * (docs/design/presentation-policy.md), drawn as a standing band-scale for the three banded
 * metrics; the rest of the family follows as rows of name, Explain control, value and evidence
 * tier. Then the vowel charts and what this recording could not give. The page's Back, the phone
 * header's Back and the browser's Back return to the reading at the scroll position it was left at.
 */
import { icon } from '../components/icons';
import type { HeaderBack } from '../components/header';
import { captureSheetsForNavigation } from '../components/sheet';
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

const CATEGORY_RANK: Record<string, number> = {
  primary: 0,
  coherence: 1,
  secondary: 2,
  detail: 3,
  warning: 9,
};
// The banded metrics, drawn as standing band-scales at the head of their family.
const SCALED = ['f0', 'pitch_expressiveness', 'formant_dispersion'];
// The history entry the page adds, so the browser's Back closes it.
const HISTORY_KEY = 'vaMeasurements';

function familyMetrics(metrics: Metric[], family: string) {
  return metrics
    .filter((m) => L.familyOf(m) === family && m.category !== 'warning' && !L.isUnmeasured(m))
    .sort((a, b) => {
      const la = L.isLead(a),
        lb = L.isLead(b);
      if (la !== lb) return la ? -1 : 1;
      return (CATEGORY_RANK[a.category] || 5) - (CATEGORY_RANK[b.category] || 5);
    });
}

function shown(metric: Metric): { value: string; detail: string | null } {
  const compact = L.compactCell(metric);
  if (compact) return compact;
  const vu = L.splitValueUnit(metric);
  if (!vu || vu.value === '') return { value: '—', detail: null };
  return {
    value: vu.unit ? vu.value + ' ' + vu.unit : vu.value,
    detail: metric.key === 'vtl_cm' ? 'Derived from dispersion' : null,
  };
}

// A row: the name with its Explain control and the value on one line, the evidence tier and what
// the value's parts are on the next. `note` stands in for the value of a metric not measured.
function row(
  metric: Metric,
  input: ReadingInput,
  opts: { docsKey?: string; lead?: boolean; note?: string } = {}
) {
  const value = opts.note === undefined ? shown(metric) : null;
  const note = opts.note ?? L.evidenceLabel(metric);
  return el('li', {
    class: 'va-measure',
    attrs: opts.lead
      ? { 'data-metric': metric.key, 'data-lead': '' }
      : { 'data-metric': metric.key },
    children: [
      el('span', {
        class: 'va-measure__name',
        children: [
          el('span', { text: L.shortLabelOf(metric) }),
          opts.note === undefined ? metricExplain(metric, input.docsLinks, opts.docsKey) : null,
        ],
      }),
      value && el('span', { class: 'va-measure__value', text: value.value }),
      note ? el('span', { class: 'va-measure__note', text: note }) : null,
      value?.detail ? el('span', { class: 'va-measure__detail', text: value.detail }) : null,
    ],
  });
}

function scaled(metric: Metric, input: ReadingInput) {
  const label = (unit: string) =>
    unit === 'cm' ? L.FALLBACK_SHORT_LABEL.vtl_cm : L.shortLabelOf(metric);
  const tier = L.evidenceLabel(metric);
  return el('div', {
    class: 'va-measures__scale',
    attrs: { 'data-metric': metric.key },
    children: [
      channelScale(metric.key, input, 'standing', label).node,
      tier ? el('p', { class: 'va-measures__tier', text: tier }) : null,
    ],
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
  return L.FAMILY_ORDER.flatMap((name) => {
    const fm = familyMetrics(metrics, name);
    if (!fm.length) return [];
    const byKey: Record<string, Metric> = {};
    fm.forEach((m) => {
      byKey[m.key] = m;
    });
    const lead: HTMLElement[] = [];
    const rows: HTMLElement[] = [];
    for (const m of fm) {
      // Jitter and shimmer share one row.
      if (m.key === 'shimmer_local' && byKey.jitter_local) continue;
      if (SCALED.includes(m.key) && m.value != null) lead.push(scaled(m, input));
      else if (m.key === 'jitter_local' && byKey.shimmer_local)
        rows.push(row(L.mergedJitterShimmer(m, byKey.shimmer_local), input, { docsKey: m.key }));
      else rows.push(row(m, input, { lead: !lead.length && !rows.length && L.isLead(m) }));
    }
    return [family(name, lead, rows)];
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
