/*
 * The top of a Studio reading at #recordings/<id> (STUDIO.md, Reading): the head with the name,
 * the date and the length and the actions Compare, All measurements and Re-analyze, the headline about
 * every banded metric, the provenance of the bands with Edit bands, the three hero band-scales
 * with their Explain controls and the recording-quality notes. On a phone the header shows Back
 * to Recordings alone, the name stays the page's title and the actions sit at the end of the
 * page. The
 * headline and the status phrases come from the same code as Compare's (metric-words.ts,
 * metric-channels.ts).
 */
import { bandScale } from '../components/band-scale';
import { button } from '../components/button';
import { icon } from '../components/icons';
import { explainControl } from '../components/explain-control';
import { openExplainSheet } from '../components/explain-sheet';
import type { HeaderBack } from '../components/header';
import { CHANNEL_DISPLAY, channelRead } from '../metric-channels';
import * as HL from '../metric-words';
import * as SL from '../settings-logic';
import { METRICS } from '../settings-metrics';
import { setControlLocked } from '../shared/control-lock';
import { el } from '../shared/dom-helpers';
import { evidence, tooltips } from '../application/catalog.json';
import { isSample } from '../adapters/sample-recording';
import type { AnalysisReport, DocsLinks } from '../application/generated';
import * as F from '../recordings-format';
import { captionPieces } from './studio-library-logic';
import { metricValue } from './metric-value';
import { parseRoute } from './routes';
import * as L from './studio-logic';
import type { Metric, StudioReport } from './types';

/** The open recording as the library names it: "Harbour reading", "Oct 15" and "0:24", and the caption "Oct 15, 0:24". */
export interface Recording {
  name: string;
  date: string | null;
  length: string | null;
  caption: string;
}
export interface ReadingHandlers {
  /** The phone header's Back state (shell.setBack), or null to leave it. */
  header(config: HeaderBack | null): void;
  back(this: void): void;
  reanalyze(): void;
  compare(): void;
  /** All measurements: opens the page of every measurement in the reading's place. */
  measurements(): void;
}
export interface ReadingInput {
  result: StudioReport;
  recording: Recording | null;
  resonanceUnit: string;
  docsLinks: DocsLinks;
}

const HEROES = ['f0', 'formant_dispersion', 'pitch_expressiveness'];
const HUES: Record<string, 'pitch' | 'resonance'> = { Pitch: 'pitch', Resonance: 'resonance' };

/** The recording a session or job names, as its library row does: "Harbour reading", "Oct 15, 0:24". */
export function recordingOf(data: {
  label?: string | null;
  filename?: string | null;
  timestamp?: string;
  duration_seconds?: number | null;
  result?: AnalysisReport | null;
}): Recording {
  const when = {
    timestamp: data.timestamp,
    duration_seconds: metricValue(data.result, 'duration_seconds') ?? data.duration_seconds,
  };
  return {
    name: F.displayName(data),
    ...F.recordingWhen(when),
    caption: captionPieces(when, false).join(', '),
  };
}

let handlers: ReadingHandlers | null = null;
let backConfig: HeaderBack | null = null;
// Re-analyze needs the recording's audio; until the audio loads both buttons stay disabled.
let reanalyzeEnabled = false;
// Hidden while the Transcript header shows "Re-analyze with your words", one button per action.
let reanalyzeHidden = false;
const reanalyzeButtons: HTMLButtonElement[] = [];

function onReading() {
  const route = parseRoute();
  return route.route === 'recordings' && route.arg !== null;
}

// The header shows Back only while a reading is the page; another route takes the header back.
export function syncHeader() {
  handlers?.header(onReading() ? backConfig : null);
}
window.addEventListener('hashchange', syncHeader);

/** The Explain control for `metric`, opening its sheet with the guide's page and this take's conditions.
 *  The sheet keeps the metric's row (a band-scale, or a cell of All measurements) and its value uncovered. */
export function metricExplain(
  metric: Metric,
  docsLinks: DocsLinks,
  docsKey = metric.key,
  conditions: string[] = []
) {
  if (!metric.tooltip) return null;
  const apparentLength = metric.key === 'vtl_cm';
  const banded = METRICS.find((entry) => entry.catalogKey === metric.key);
  const name = banded?.name ?? (apparentLength ? L.shortLabelOf(metric) : metric.label);
  const explanation =
    banded?.explanation ?? (apparentLength ? tooltips.vtl_cm : L.explanationOf(metric));
  return explainControl({
    metric: banded?.key ?? name,
    onPress: (opener) =>
      openExplainSheet(
        {
          key: metric.key,
          name,
          explanation,
          evidence,
          conditions,
          hue: banded?.key ?? HUES[L.familyOf(metric)],
          readMore: Object.hasOwn(docsLinks, docsKey) ? docsLinks[docsKey] : null,
        },
        opener,
        opener.closest<HTMLElement>('.va-band-scale, .va-measure')
      ),
  });
}

/**
 * The band-scale of one banded metric (f0, formant_dispersion, pitch_expressiveness) read against
 * its band: the reading's heroes and the families of All measurements. `label` defaults to the
 * channel's name ("Pitch"); `labelFor` gets the unit shown, Hz or cm for resonance.
 */
export function channelScale(
  key: string,
  input: ReadingInput,
  size: 'hero' | 'standing',
  labelFor?: (unit: string) => string
) {
  const metrics = (input.result.metrics || []).filter(Boolean);
  const channel = CHANNEL_DISPLAY[key];
  const metric = L.byKey(metrics, key);
  const raw = metric?.value ?? null;
  const approx = L.lowConfidence(metric);
  const target = channel.target as string;
  const { read, band, reading } = channelRead(
    key,
    raw,
    null,
    input.result.targets || {},
    input.result.near_margins || {},
    input.resonanceUnit,
    { tolerance: input.result.band_edge_tolerances?.[target], approx }
  );
  const node = bandScale({
    metric: read.metric,
    size,
    label: labelFor ? labelFor(read.unit) : channel.label,
    value: raw,
    band,
    reading,
    unit: channel.unit,
    fallback: { min: channel.min, max: channel.max },
    format: read.unit === 'cm' ? (hz: number) => HL.valueText(SL.vtlCm(hz) ?? 0, 'cm') : undefined,
    explain: metric
      ? (metricExplain(metric, input.docsLinks, key, L.confidenceConditions(metric, metrics)) ??
        undefined)
      : undefined,
    lowConfidence: approx,
  });
  return { read, node };
}

function heroes(input: ReadingInput) {
  return HEROES.map((key) => channelScale(key, input, 'hero'));
}

function provenance(banded: boolean, presented: AnalysisReport['presented_profile']) {
  // The sample's bands are the sample profile's, which no setting changes.
  if (isSample(parseRoute().arg) && presented) {
    return el('p', {
      class: 'va-reading__provenance',
      attrs: { 'data-block': 'report-profile' },
      text: `Bands from the ${presented.display_name.toLowerCase()}.`,
    });
  }
  const lead = banded ? 'Bands from your reference profile. ' : 'No bands yet. ';
  return el('p', {
    class: 'va-reading__provenance',
    attrs: { 'data-block': 'report-profile' },
    children: [
      document.createTextNode(lead),
      el('a', {
        class: 'va-link',
        attrs: { href: '#settings' },
        text: banded ? 'Edit bands' : 'Choose a profile',
      }),
    ],
  });
}

function qualityNotes(metrics: Metric[]) {
  const notes = L.recordingQualityNotes(metrics);
  return notes.length
    ? el('div', {
        class: 'va-reading__quality',
        attrs: { 'data-block': 'recording_quality' },
        children: [
          el('h2', { class: 'va-reading__quality-title', text: 'Recording quality' }),
          el('ul', { children: notes.map((note) => el('li', { text: note })) }),
        ],
      })
    : null;
}

// The head: the name, then the date and the length as two pieces ("Free practice", "Oct 28",
// "5:40"), and the actions; a phone puts the pieces under the name and the actions at the end.
function head(recording: Recording | null) {
  if (!recording) return null;
  const when = [
    recording.date && el('span', { class: 'va-reading__date', text: recording.date }),
    recording.length && el('span', { class: 'va-reading__length', text: recording.length }),
  ].filter(Boolean) as HTMLElement[];
  return el('div', {
    class: 'va-reading__head',
    children: [
      el('h1', {
        class: 'va-reading__title',
        children: [
          el('span', {
            class: 'va-reading__name',
            attrs: { id: 'reading-name' },
            text: recording.name,
          }),
          when.length ? document.createTextNode(' ') : null,
          when.length
            ? el('span', {
                class: 'va-reading__when',
                children: when.flatMap((piece, i) =>
                  i ? [document.createTextNode(' '), piece] : [piece]
                ),
              })
            : null,
        ],
      }),
      actions(true),
    ],
  });
}

/** Dense in the head from 640 px, full height at the end of a phone's page. */
function actions(inHead: boolean) {
  const compare = button({
    label: 'Compare',
    kind: 'secondary',
    dense: inHead,
    onPress: () => handlers?.compare(),
  });
  compare.classList.add('va-reading__compare');
  const all = button({
    label: 'All measurements',
    kind: 'secondary',
    dense: inHead,
    onPress: () => handlers?.measurements(),
  });
  let reanalyze: HTMLButtonElement | null = null;
  if (!isSample(parseRoute().arg)) {
    reanalyze = button({
      label: 'Re-analyze',
      kind: 'secondary',
      dense: inHead,
      onPress: () => handlers?.reanalyze(),
    });
    setControlLocked(reanalyze, !reanalyzeEnabled);
    reanalyze.prepend(icon('rotate-ccw', 20));
    if (inHead) reanalyze.id = 'reanalyze-btn';
    syncReanalyzeVisibility(reanalyze);
    reanalyzeButtons.push(reanalyze);
  }
  return el('div', {
    class: 'va-reading__actions',
    attrs: { 'data-place': inHead ? 'head' : 'end' },
    children: [compare, all, reanalyze],
  });
}

/** Enables or disables Re-analyze wherever the reading shows it. */
export function setReanalyze(enabled: boolean) {
  reanalyzeEnabled = enabled;
  for (const node of reanalyzeButtons) setControlLocked(node, !enabled);
}
function syncReanalyzeVisibility(node: HTMLButtonElement) {
  // Preserve the desktop action row so correcting a word cannot move the transcript.
  if (node.id === 'reanalyze-btn') node.style.visibility = reanalyzeHidden ? 'hidden' : '';
  else node.hidden = reanalyzeHidden;
}

/** Hides Re-analyze wherever the reading shows it while the Transcript header offers its own. */
export function hideReanalyze(hidden: boolean) {
  reanalyzeHidden = hidden;
  reanalyzeButtons.forEach(syncReanalyzeVisibility);
}
export function canReanalyze() {
  return reanalyzeEnabled;
}

function setBack() {
  // The frames' phone header is Back alone; the page keeps the name.
  backConfig = handlers ? { label: 'Recordings', title: '', onBack: handlers.back } : null;
  syncHeader();
}

/** Gives the phone header the reading's Back while a page stands in for a reading (pending-reading.ts). */
export function showReadingBack() {
  setBack();
}

/**
 * Renders the top of the reading into `host` and the phone's end-of-page actions into `end`,
 * replacing what was there.
 */
export function renderReading(host: HTMLElement, end: HTMLElement | null, input: ReadingInput) {
  const items = heroes(input);
  const reads = items.map((item) => item.read);
  const headline = HL.headline(reads);
  reanalyzeButtons.length = 0;
  host.replaceChildren(
    el('section', {
      class: 'va-reading',
      attrs: { 'data-block': 'reading' },
      children: [
        head(input.recording),
        headline ? el('h2', { class: 'va-reading__headline', text: headline }) : null,
        provenance(
          reads.some((read) => read.band),
          input.result.presented_profile
        ),
        el('div', { class: 'va-reading__heroes', children: items.map((item) => item.node) }),
        qualityNotes((input.result.metrics || []).filter(Boolean)),
      ],
    })
  );
  host.classList.remove('hidden');
  end?.replaceChildren(actions(false));
  setBack();
}

export function clearReading(host: HTMLElement | null, end: HTMLElement | null) {
  host?.replaceChildren();
  host?.classList.add('hidden');
  end?.replaceChildren();
  reanalyzeButtons.length = 0;
  backConfig = null;
  syncHeader();
}

export function setReadingHandlers(next: ReadingHandlers) {
  handlers = next;
}
