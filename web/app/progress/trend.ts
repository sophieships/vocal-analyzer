/*
 * The trend (PROGRESS.md): "How your pitch has moved", with a Metric and a Range control, the
 * chart, its legend when both series are drawn, and a link that opens the Recordings
 * compare of the widest compatible pair in range. Values stay canonical (Hz or ST, from the
 * whole-recording headlines); resonance numbers follow the resonance-unit preference. The value
 * axis is the band-scale's (band-domain.ts); without a band it spans the values drawn.
 */
import { bandReading } from '../band-status';
import { domainFor, type Domain } from '../components/band-domain';
import { chartLegend, type LegendSample } from '../components/chart-legend';
import { sectionHeader } from '../components/section-header';
import { segmented } from '../components/segmented';
import { methodBreaks, trendChart, type TrendPoint } from '../components/trend-chart';
import {
  CHANNEL_DISPLAY,
  RESONANCE_SCALE_CHANNEL,
  SIMILARITY_CHANNEL,
  channelBand,
} from '../metric-channels';
import { speechDetails } from '../speech-details';
import { earCalibration } from '../practice/ear-calibration';
import { phoneLayout } from '../phone-layout';
import { icon } from '../components/icons';
import * as M from './trend-math';
import { transferNotes } from './transfer';
import * as F from '../recordings-format';
import * as SL from '../settings-logic';
import { el } from '../shared/dom-helpers';
import { captureMismatches, compareArg, setupWarning } from '../studio/compare-logic';
import type { Contracts } from '../application/contracts';

type Session = Contracts['SessionList']['items'][number];
export type TrendRange = '30' | '90' | 'all';
export interface TrendInput {
  /** Newest first, as the session list serves them. */
  sessions: Session[];
  practiceRecords: M.PracticeRecord[];
  targets: NonNullable<Contracts['SessionList']['targets']>;
  nearMargins: NonNullable<Contracts['SessionList']['near_margins']>;
  resonanceUnit: string;
  similarity: Contracts['SimilarityTrajectory'] | null;
  field: string;
  range: TrendRange;
  now: number;
  onField(this: void, field: string): void;
  onRange(this: void, range: TrendRange): void;
}

const DAY_MS = 86400000;
const RANGES: Array<{ value: TrendRange; label: string }> = [
  { value: '30', label: '30 days' },
  { value: '90', label: '90 days' },
  { value: 'all', label: 'All' },
];

/** The value axis: the band's domain, or the values drawn plus a tenth of their spread on each side. */
export function trendDomain(
  values: number[],
  band: { low: number; high: number } | null,
  near: { low: number; high: number } | null
): Domain {
  const low = Math.min(...values),
    high = Math.max(...values);
  const pad = (high - low) / 10 || Math.max(Math.abs(low) / 20, 0.1);
  return domainFor(band, { near, fallback: { min: low - pad, max: high + pad } });
}

/** The trend section, or null before there is any recording or practice take. */
export function trendSection(input: TrendInput) {
  if (!input.sessions.length && !input.practiceRecords.length) return null;
  const similarityPoints = M.similaritySeries(input.similarity);
  const offerSimilarity = similarityPoints.length >= 2;
  const offerResonanceScale = input.sessions.some((s) => {
    const value = s.headlines?.resonance_scale;
    return value != null && isFinite(value);
  });
  const channel =
    input.field === SIMILARITY_CHANNEL.key && offerSimilarity
      ? SIMILARITY_CHANNEL
      : input.field === RESONANCE_SCALE_CHANNEL.key && offerResonanceScale
        ? RESONANCE_SCALE_CHANNEL
        : (CHANNEL_DISPLAY[input.field] ?? CHANNEL_DISPLAY.f0);
  const similarity = channel.key === SIMILARITY_CHANNEL.key;
  const resonanceScale = channel.key === RESONANCE_SCALE_CHANNEL.key;
  const metric = similarity
    ? 'similarity'
    : resonanceScale
      ? 'resonance'
      : (channel.target as 'pitch' | 'resonance' | 'expressiveness');
  const noun = channel.label.toLowerCase();
  const days = input.range === 'all' ? null : Number(input.range);
  const inRange = <T extends M.TrendPoint>(points: T[]) =>
    days === null ? points : M.filterRecentPoints(points, days, input.now);

  const everyRecording: Array<TrendPoint & { id: string }> = similarity
    ? similarityPoints.map((p) => ({ t: p.t, v: p.v, id: p.sessionId ?? '' }))
    : input.sessions
        .flatMap((s) => {
          const value = s.headlines?.[channel.key];
          return value == null || !isFinite(value)
            ? []
            : [{ t: s.timestamp, v: value, method: s.method_versions?.[channel.key], id: s.id }];
        })
        .sort((a, b) => Date.parse(a.t) - Date.parse(b.t));
  const sessions = new Map(input.sessions.map((s) => [s.id, s]));
  const segment: NonNullable<Session['audio_info']>[] = [];
  let previous: Session['audio_info'];
  // The first visible recording can differ from a setup or method just outside the range.
  let boundary = -Infinity;
  const history = everyRecording.map((point, index) => {
    const session = sessions.get(point.id);
    const capture = session?.audio_info;
    const lowConfidence = channel.key === 'f0' && session?.pitch_confidence === 'low';
    // Check past untagged uploads for known changes. Otherwise only the adjacent
    // pair decides whether to join the dots.
    const different =
      capture && segment.find((earlier) => captureMismatches(earlier, capture).length);
    const warning = index ? setupWarning(different ?? previous, capture) : null;
    if (different) segment.length = 0;
    if (capture) segment.push(capture);
    previous = capture;
    if (
      warning?.kind === 'changed' ||
      (index > 0 && point.method !== everyRecording[index - 1].method)
    )
      boundary = Date.parse(point.t);
    return {
      ...point,
      setup: warning?.kind,
      subject: warning?.subject,
      reason: warning?.reason,
      lowConfidence,
    };
  });
  const recordings = inRange(history);
  const transitions = recordings.filter((p) => p.setup === 'changed');
  const unknown = recordings.some((p) => p.setup === 'unknown');
  const uncertain = recordings.some((p) => p.lowConfidence);
  const selected = recordings.flatMap((p) => sessions.get(p.id) ?? []);
  const practice = inRange(M.practiceSeries(M.clusterPractice(input.practiceRecords), channel.key));
  const rawBand = similarity || resonanceScale ? null : channelBand(channel, input.targets);
  const band = rawBand ? { low: rawBand[0], high: rawBand[1] } : null;
  const cm = channel.key === 'formant_dispersion' && input.resonanceUnit === 'vtl_cm';
  const format = (v: number) =>
    resonanceScale
      ? v.toFixed(2) + '×'
      : cm
        ? (SL.vtlCm(v) ?? 0).toFixed(1)
        : v.toFixed(channel.digits);
  const unit = cm ? 'cm' : channel.unit;

  const header = sectionHeader({
    title:
      channel.key === 'f0' || channel.key === 'formant_dispersion' || transitions.length || unknown
        ? channel.label + ' over time'
        : 'How your ' + noun + ' has moved',
    id: 'progress-trend-title',
    controls: [
      segmented({
        label: 'Metric',
        value: channel.key,
        onChange: input.onField,
        options: Object.values(CHANNEL_DISPLAY)
          .map((c) => ({ value: c.key, label: c.label }))
          .concat(
            offerResonanceScale
              ? [{ value: RESONANCE_SCALE_CHANNEL.key, label: RESONANCE_SCALE_CHANNEL.label }]
              : []
          )
          .concat(offerSimilarity ? [{ value: SIMILARITY_CHANNEL.key, label: 'Similarity' }] : []),
      }),
      segmented({ label: 'Range', value: input.range, onChange: input.onRange, options: RANGES }),
    ],
  });

  const summaries: string[] = [];
  if (channel.key === 'f0') {
    const since = days == null ? boundary : Math.max(input.now - days * DAY_MS, boundary);
    const records = input.practiceRecords.filter((r) => Date.parse(r.timestamp) >= since);
    const calibration = earCalibration(records);
    if (calibration) summaries.push(calibration);
    summaries.push(...transferNotes(records));
    const visible = input.sessions.filter((s) => Date.parse(s.timestamp) >= since);
    const pitch = visible.find((s) => s.pitch_iqr_hz != null);
    const sibilants = visible.find((s) => s.sibilant_cog_hz != null);
    for (const reading of new Set([pitch, sibilants])) {
      if (!reading) continue;
      const details = speechDetails(
        reading === pitch ? reading.pitch_iqr_hz : null,
        reading === sibilants ? reading.sibilant_cog_hz : null,
        reading.sibilant_duration_s
      );
      if (details)
        summaries.push('Saved reading · ' + F.dateLabel(reading.timestamp) + ' · ' + details);
    }
  }
  const notes: string[] = [];
  let body: Element;
  const drawn: TrendPoint[] = [...recordings, ...practice];
  if (!drawn.length) {
    body = el('p', {
      class: 'va-trend__empty va-body',
      text:
        days === null
          ? 'No recordings with a ' + noun + ' reading yet.'
          : 'No ' + noun + ' reading to show for the last ' + days + ' days.',
    });
  } else {
    const times = drawn.map((p) => Date.parse(p.t));
    const near = band
      ? bandReading(metric, null, band, channel.unit, { marginSt: input.nearMargins[metric] }).near
      : null;
    body = trendChart({
      metric,
      recordings,
      practice,
      band,
      format,
      dateLabel: F.dateLabel,
      label:
        channel.label +
        ' trend' +
        (band
          ? ', against your band ' +
            format(cm ? band.high : band.low) +
            '–' +
            format(cm ? band.low : band.high) +
            ' ' +
            unit
          : ''),
      domain: similarity
        ? toDomain(M.similarityDomain(drawn.map((p) => p.v)))
        : trendDomain(
            drawn.map((p) => p.v),
            band,
            near
          ),
      time:
        days === null
          ? { from: Math.min(...times), to: Math.max(...times) }
          : { from: input.now - days * DAY_MS, to: input.now },
      // From 640 px the chart takes the height the window leaves (PROGRESS.md); a phone keeps 208 px.
      fill: () => phoneLayout?.matches === false,
    });
  }
  if (everyRecording.length === 1 && !similarity && !uncertain)
    notes.push('Your trend starts with your next recording.');
  const changes = (['setup', 'conditions'] as const).flatMap((subject) => {
    const same = transitions.filter((p) => p.subject === subject);
    const last = same.at(-1);
    if (!last) return [];
    const when = (same.length > 1 ? 'most recently ' : '') + 'on ' + F.dateLabel(last.t);
    return ['Recording ' + subject + ' changed ' + when + '. ' + last.reason];
  });
  if (changes.length)
    notes.push(
      changes.join(' ') + ' The line breaks at each change because it can affect the readings.'
    );
  if (unknown)
    notes.push(
      'Recording setup unknown. The line breaks where we can’t verify that the microphone stayed the same.'
    );
  if (uncertain) notes.push('Pitch readings with low confidence appear as separate dots.');
  const variation = resonanceScale ? M.scaleUncertainty(selected) : null;
  if (variation) notes.push(variation);
  if (methodBreaks(recordings)) {
    notes.push(
      channel.label +
        ' measurement corrected: recordings on either side of the change were measured ' +
        'differently, so the line is not joined across it.'
    );
  }
  if (
    metric !== 'pitch' &&
    M.practiceSeries(M.clusterPractice(input.practiceRecords), 'f0').length
  ) {
    notes.push('Practice takes show on the pitch view only.');
  }
  if (similarity) notes.push(similarityNote(input.similarity));
  if (resonanceScale) {
    notes.push(
      'The training average is 1.00×. Resonance scale has no band. ' +
        'Recordings under 3 s voiced, below 16 kHz, or on a single vowel withhold this reading.'
    );
  }

  const legend: Array<{ sample: LegendSample; label: string }> = [
    { sample: 'line', label: 'Recordings' },
    { sample: 'dashed', label: 'Practice' },
  ];
  if (band) legend.push({ sample: 'lane', label: 'Your band' });
  const pair = M.compareEligible(selected, input.practiceRecords);
  const footer = [
    recordings.length && practice.length ? chartLegend(metric, legend) : null,
    pair ? compareLink(pair.aId, pair.bId, recordings) : null,
  ].filter((node) => node !== null);
  const chart = el('section', {
    class: 'va-trend',
    attrs: { 'data-block': 'progress_chart', 'aria-labelledby': 'progress-trend-title' },
    children: [
      header,
      body,
      ...notes.map((text) => el('p', { class: 'va-trend__note va-caption', text })),
      footer.length ? el('div', { class: 'va-trend__footer', children: footer }) : null,
    ],
  });
  return { chart, summaries };
}

function toDomain(range: { lo: number; hi: number }): Domain {
  return { min: range.lo, max: range.hi };
}

function similarityNote(trajectory: Contracts['SimilarityTrajectory'] | null) {
  const ref = trajectory?.reference;
  const label = ref?.label ? ' (“' + ref.label + '”)' : '';
  const reference =
    ref?.kind === 'speaker_reference'
      ? 'your saved self-reference'
      : 'your earliest compatible saved voice';
  return (
    'Similarity to ' + reference + label + '. Higher means more alike; it is not a gender score.'
  );
}

// "Hear Sep 1 against Oct 14": the Recordings comparison of the pair in range.
function compareLink(aId: string, bId: string, recordings: Array<TrendPoint & { id: string }>) {
  const date = (id: string) => F.dateLabel(recordings.find((p) => p.id === id)?.t) ?? '';
  return el('a', {
    class: 'va-btn va-btn--quiet va-trend__compare',
    attrs: { href: '#' + compareArg(aId, bId) },
    children: [
      icon('play', 16),
      el('span', { text: 'Hear ' + date(aId) + ' against ' + date(bId) }),
    ],
  });
}
