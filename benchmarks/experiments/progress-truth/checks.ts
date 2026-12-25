/**
 * Opens Progress for a simulated learner on one day, reads what the page says and draws, and
 * compares each statement with the year that is known. The page is the app's own trendSection.
 */
import { channelBand, CHANNEL_DISPLAY } from '../../../web/app/metric-channels';
import { fullyBlind, pitchOutcome } from '../../../web/app/practice/ear-calibration';
import { trendDomain, trendSection, type TrendRange } from '../../../web/app/progress/trend';
import {
  clusterPractice,
  dayKeyOf,
  median,
  practiceSeries,
  type PracticeRecord,
} from '../../../web/app/progress/trend-math';
import type { Contracts } from '../../../web/app/application/contracts';
import { DAY_MS, YEAR_START, type Learner } from './learners';

export type Targets = Contracts['Targets'];
/** `said`: the page made this statement. `wrong`: the known year contradicts it. */
export type Tally = Record<string, { said: boolean; wrong: boolean }>;
export type Direction = 'up' | 'flat' | 'down';

export interface PageView {
  learner: Learner;
  day: number;
  metric: string;
  range: TrendRange;
  targets: Targets;
}

const RANGE_DAYS = { '30': 30, '90': 90, all: Infinity };
/** A difference counts as visible at a twentieth of the chart's height, about 9 px. */
const VISIBLE = 0.05;

export const dayOf = (timestamp: string) => (Date.parse(timestamp) - YEAR_START) / DAY_MS;
export const direction = (change: number, limit: number): Direction =>
  change >= limit ? 'up' : change <= -limit ? 'down' : 'flat';

/** The records the page would load on `day`. */
export function until(learner: Learner, day: number) {
  const past = (row: { timestamp: string }) => dayOf(row.timestamp) < day + 1;
  return {
    sessions: learner.sessions.filter(past),
    practice: learner.practice.filter(past),
  };
}

export function openProgress(view: PageView, records = until(view.learner, view.day)) {
  const section = trendSection({
    sessions: records.sessions,
    practiceRecords: records.practice,
    targets: view.targets.targets,
    nearMargins: view.targets.near_margins ?? {},
    resonanceUnit: 'hz',
    similarity: null,
    field: view.metric,
    range: view.range,
    now: YEAR_START + (view.day + 1) * DAY_MS,
    onField() {},
    onRange() {},
  })!;
  return {
    title: section.chart.querySelector('h2, h3')?.textContent ?? '',
    notes: Array.from(section.chart.querySelectorAll('.va-trend__note, .va-trend__empty')).map(
      (node) => node.textContent
    ),
    link: section.chart.querySelector('a')?.getAttribute('href') ?? null,
    summaries: section.summaries,
  };
}

/** Three percentages from a Blind summary, oldest first, or null when it gives none. */
export function percentages(summary: string) {
  const match = /(\d+)%, (\d+)%, (\d+)%\.$/.exec(summary);
  return match && match.slice(1).map(Number);
}

/** The days behind those percentages: the latest three with the latest take's comparison key. */
function comparedDays(takes: PracticeRecord[]) {
  const scored = takes.flatMap((take) => {
    const outcome = pitchOutcome(take);
    return outcome ? [{ day: dayOf(take.timestamp), key: outcome.key }] : [];
  });
  const key = scored.at(-1)?.key;
  const days = new Set(scored.filter((row) => row.key === key).map((row) => Math.floor(row.day)));
  return Array.from(days).slice(-3);
}

/** Days with a scored Blind take of the latest exercise, whatever its anchor was. */
export function sameExerciseDays(takes: PracticeRecord[]) {
  const scored = takes.filter((take) => pitchOutcome(take));
  const latest = scored.at(-1);
  return new Set(
    scored
      .filter((take) => take.exercise_id === latest?.exercise_id)
      .map((take) => dayKeyOf(Date.parse(take.timestamp)))
  ).size;
}

/** How far the dots and the known voice each move from the first dot to the last. */
export function lineAndTruth(
  points: { t: string; v: number }[],
  truth: (day: number) => number,
  height: number
) {
  const [first, last] = [points[0], points.at(-1)!];
  return {
    drawn: direction((last.v - first.v) / height, VISIBLE),
    known: direction((truth(dayOf(last.t)) - truth(dayOf(first.t))) / height, VISIBLE),
  };
}

export function checkPage(view: PageView): Tally {
  const { learner, metric, day } = view;
  const records = until(learner, day);
  const page = openProgress(view, records);
  const tally: Tally = {};
  const say = (name: string, said: boolean, wrong: boolean) => {
    tally[name] = { said, wrong: said && wrong };
  };
  const from = day + 1 - RANGE_DAYS[view.range];
  const inRange = <T extends { timestamp: string }>(rows: T[]) =>
    rows.filter((row) => dayOf(row.timestamp) >= from);
  const recordings = inRange(records.sessions);
  const practice = inRange(records.practice);
  const note = (start: string) => page.notes.find((text) => text.startsWith(start));

  // No learner's expressiveness changes, so a title that says it moved is wrong.
  if (metric === 'pitch_expressiveness')
    say('title: has moved', page.title.startsWith('How your'), true);

  const takes = new Set(records.practice.map((take) => take.id));
  const drawnTakes = recordings.some(
    (row) => row.headlines?.[metric] != null && takes.has(row.record_id ?? '')
  );
  say('note: practice on the pitch view only', !!note('Practice takes show'), drawnTakes);

  const setup = note('Recording setup changed');
  const sameMicrophone = learner.history !== 'new microphone' || day < 180;
  if (sameMicrophone && metric === 'f0') say('note: recording setup changed', !!setup, true);

  say(
    'empty: nothing recorded',
    page.notes.some((text) => text.startsWith('Nothing recorded')),
    recordings.length + practice.length > 0
  );

  const pair = /^#recordings\/(.+)\/vs\/(.+)$/.exec(page.link ?? '');
  if (pair && metric === 'f0') {
    const kinds = pair.slice(1).map((id) => learner.speech.get(id));
    const mixed = kinds[0] !== kinds[1];
    const exercise = kinds.includes('exercise');
    say('link: pairs an exercise with speech', true, mixed && exercise);
    say('link: pairs a reading with conversation', true, mixed && !exercise);
  }

  if (metric === 'resonance_scale') {
    const scale = recordings.filter((row) => row.headlines?.resonance_scale != null);
    const limit = /differences under about ([\d.]+)%/.exec(note('Even on the same setup') ?? '');
    const known = learner.truePitchSt(day) - learner.truePitchSt(Math.max(0, from));
    if (limit && scale.length > 1 && Math.abs(known) < 0.1 && sameMicrophone) {
      // Newest first: the latest two readings, the pair the note takes its number from.
      const [a, b] = scale.map((row) => row.headlines!.resonance_scale);
      say('note: scale variation', true, Math.abs(100 * Math.log(a / b)) > Number(limit[1]));
    }
  }
  if (metric === 'f0') checkSummaries(view, page.summaries, inRange(records.practice), say);
  return tally;
}

function checkSummaries(
  { learner, day }: PageView,
  summaries: string[],
  practice: PracticeRecord[],
  say: (name: string, said: boolean, wrong: boolean) => void
) {
  // Oldest first. A new microphone is a real reason to start again, so its earlier takes go.
  const blind = practice
    .filter((take) => fullyBlind(take) && dayOf(take.timestamp) >= microphoneSince(learner, day))
    .reverse();
  const carryover = blind.filter((take) => take.exercise_id === 'carryover-prompt');
  const retention = blind.filter((take) => take.exercise_id !== 'carryover-prompt');
  for (const [label, name, takes] of [
    ['Blind retention', 'retention', retention],
    ['Blind carryover', 'carryover', carryover],
  ] as const) {
    const summary = summaries.find((text) => text.startsWith(label));
    if (!summary) continue;
    const values = percentages(summary);
    // The takes left after the page starts again at each setup change it reports.
    const counted = takes.slice(-Number(/· (\d+) take/.exec(summary)![1]));
    const enough = sameExerciseDays(takes) >= 3;
    const kept = sameExerciseDays(counted) >= 3;
    say(`${name}: too few comparable days`, !values, enough);
    say(`${name}: too few, because the target moved`, !values && enough, kept);
    say(`${name}: too few, because the setup "changed"`, !values && enough, !kept);
    if (!values) continue;
    const days = comparedDays(counted);
    const known = learner.truePitchSt(days.at(-1)!) - learner.truePitchSt(days[0]);
    const moved = direction(values[2] - values[0], 10);
    say(`${name}: percentages span a real gain of half a semitone`, true, known >= 0.5);
    say(`${name}: rises 10 points with no gain`, known < 0.5, moved === 'up');
    say(`${name}: falls 10 points with no loss`, known > -0.5, moved === 'down');
  }
  const ear = /^In (\d) of your last 3/.exec(
    summaries.find((text) => text.startsWith('In ')) ?? ''
  );
  if (ear && !learner.hearsPitch) say('ear: 3 of 3 from a random rater', true, ear[1] === '3');
  if (ear && learner.hearsPitch)
    say('ear: 0 or 1 of 3 from a rater who hears it', true, Number(ear[1]) < 2);
}

/** The day the current microphone was first used. */
const microphoneSince = (learner: Learner, day: number) =>
  learner.history === 'new microphone' && day >= 180 ? 180 : 0;

/** The first and last dots of each series against the known voice. */
export function checkLines(view: PageView) {
  const { learner, metric, targets } = view;
  const { sessions, practice } = until(learner, view.day);
  const from = view.day + 1 - RANGE_DAYS[view.range];
  const recent = <T extends { t: string }>(rows: T[]) => rows.filter((p) => dayOf(p.t) >= from);
  const points = sessions
    .flatMap((row) => {
      const v = row.headlines?.[metric];
      return v == null ? [] : [{ t: row.timestamp, v, kind: learner.speech.get(row.id)! }];
    })
    .reverse();
  const solid = recent(points);
  const dashed = recent(practiceSeries(clusterPractice(practice), metric));
  const band = channelBand(CHANNEL_DISPLAY[metric], targets.targets)!;
  const domain = trendDomain([], { low: band[0], high: band[1] }, null);
  const height = domain.max - domain.min;
  const values = solid.map((p) => p.v);
  const free = trendDomain(values.length ? values : [0], null, null);
  const spread = Math.max(...values) - Math.min(...values);
  // Dots on both sides of a real microphone change are not comparable. The page can also break
  // the line at a false one, so this compares dots, whether or not a line joins them.
  const oneMicrophone =
    learner.history !== 'new microphone' || view.day < 180 || Math.max(0, from) >= 180;
  const start = median(points.slice(0, 20).map((p) => p.v))!;
  // Expressiveness stays the same all year; resonance follows pitch by 15 Hz a semitone.
  const truth = (day: number) =>
    metric === 'f0'
      ? start * 2 ** (learner.truePitchSt(day) / 12)
      : metric === 'formant_dispersion'
        ? 15 * learner.truePitchSt(day)
        : 0;
  const compare = (rows: { t: string; v: number }[]) =>
    rows.length > 1 && oneMicrophone ? lineAndTruth(rows, truth, height) : null;
  return {
    solid: compare(solid),
    dashed: compare(dashed),
    points: oneMicrophone ? solid : [],
    truth,
    height,
    /** The share of the chart's height the dots cover, with the band and with Tracking only. */
    filled: {
      band: Math.min(1, spread / height),
      trackingOnly: spread / (free.max - free.min),
    },
  };
}
