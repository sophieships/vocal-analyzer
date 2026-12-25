/**
 * Runs the study on every core and prints its tables as Markdown.
 *
 *   npm ci --prefix tests/web_golden
 *   TZ=UTC node_modules/.bin/tsx benchmarks/experiments/progress-truth/run.ts [learners] [seed] [roomDb]
 *
 * `roomDb` sets the spread of both the room noise and the speaking level.
 */
import { fork } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { availableParallelism } from 'node:os';
import { fileURLToPath } from 'node:url';
import type { TrendRange } from '../../../web/app/progress/trend';
import { resolveTargets } from '../../../web/app/application/targets';
import { fullyBlind } from '../../../web/app/practice/ear-calibration';
import { loadVocalCore } from '../../../web/vocal-core/vocal-core';
import { checkLines, checkPage, type PageView } from './checks';
import { captures, changeInShare, dailyShares, setupChanges, steadyLine } from './rules';
import { GOAL, HISTORIES, simulateLearner, SPREAD, type History, type Learner } from './learners';

const METRICS = ['f0', 'formant_dispersion', 'pitch_expressiveness', 'resonance_scale'];
const RANGES: TrendRange[] = ['30', '90', 'all'];
/** Progress is opened every four weeks. */
const OPENED = Array.from({ length: 13 }, (_, i) => 28 * (i + 1) - 1);
const GAINS: History[] = ['steady gain', 'plateau', 'month off'];
const UNCHANGED = HISTORIES.filter((h) => !GAINS.includes(h) && h !== 'gain that fades');
const SECTIONS = {
  statements: 'Statements',
  lines: 'First dot against last dot, as drawn',
  steady: 'First four against last four weekly readings',
  shares: 'Blind share in the band, first against last days, any anchor',
};

/** How often a case came up, how often the known year contradicts it, and for which learners. */
interface Count {
  said: number;
  wrong: number;
  people: number[];
  misled: number[];
}
type Counts = Record<string, Count>;
interface Part {
  counts: Counts;
  filled: Record<string, number[]>;
  rows: string[][];
}
type Job = { from: number; to: number; seed: number; roomDb: number } | { setupDb: number };

const percent = (part: number, whole: number) =>
  whole ? `${((100 * part) / whole).toFixed(1)}%` : 'none';
const row = (cells: (string | number)[]) => console.log(`| ${cells.join(' | ')} |`);
function table(title: string, head: string[], rows: (string | number)[][]) {
  console.log(`\n${title}\n`);
  row(head);
  row(head.map(() => '---'));
  rows.forEach(row);
}

function add(counts: Counts, key: string, learner: number, said: boolean, wrong: boolean) {
  if (!said) return;
  const count = (counts[key] ??= { said: 0, wrong: 0, people: [], misled: [] });
  count.said += 1;
  if (!count.people.includes(learner)) count.people.push(learner);
  if (!wrong) return;
  count.wrong += 1;
  if (!count.misled.includes(learner)) count.misled.push(learner);
}

async function study({ from, to, seed, roomDb }: Extract<Job, { from: number }>): Promise<Part> {
  const { JSDOM } = createRequire(
    new URL('../../../tests/web_golden/package.json', import.meta.url)
  )('jsdom') as {
    JSDOM: new (html: string) => { window: Window & typeof globalThis };
  };
  globalThis.document = new JSDOM('<body></body>').window.document;
  const wasm = new URL('../../../web/vocal-core/vocal_core_wasm.wasm', import.meta.url);
  const core = await loadVocalCore(new WebAssembly.Module(readFileSync(wasm)));
  const targets = resolveTargets({ goal_profile: GOAL }, { target_overrides: {} }, core);
  const spread = { ...SPREAD, noiseFloorDb: roomDb, voiceLevelDb: roomDb };
  const counts: Counts = {};
  const filled: Part['filled'] = {};
  for (let id = from; id < to; id++) {
    const learner = await simulateLearner(core, id, seed, spread);
    for (const day of OPENED)
      for (const metric of METRICS)
        for (const range of RANGES) {
          const view: PageView = { learner, day, metric, range, targets };
          for (const [name, { said, wrong }] of Object.entries(checkPage(view))) {
            add(counts, `statements|${name}`, id, said, wrong);
            add(counts, `${learner.history}|${name}`, id, said, wrong);
          }
          if (metric === 'resonance_scale') continue;
          const share = countLines(view, counts);
          if (learner.history !== 'no change' || range !== 'all' || day !== OPENED.at(-1)) continue;
          (filled[`${metric}, with a band`] ??= []).push(share.band);
          (filled[`${metric}, Tracking only`] ??= []).push(share.trackingOnly);
        }
    countShares(learner, counts);
  }
  return { counts, filled, rows: [] };
}

function countLines(view: PageView, counts: Counts) {
  const { learner, metric, range } = view;
  const { solid, dashed, points, truth, height, filled } = checkLines(view);
  const readings = points.filter((point) => point.kind === 'reading');
  for (const [section, name, line] of [
    ['lines', 'solid', solid],
    ['lines', 'dashed', dashed],
    ['steady', 'readings', steadyLine(readings, truth, height, 4)],
  ] as const) {
    if (!line) continue;
    const key = `${section}|${metric}, ${range}, ${name}`;
    const flat = line.known === 'flat';
    add(counts, `${key}: rises with no gain`, learner.id, flat, line.drawn === 'up');
    add(counts, `${key}: falls with no loss`, learner.id, flat, line.drawn === 'down');
    add(counts, `${key}: hides a gain`, learner.id, line.known === 'up', line.drawn !== 'up');
  }
  return filled;
}

function countShares(learner: Learner, counts: Counts) {
  const blind = learner.practice.filter(
    (take) => fullyBlind(take) && take.exercise_id === 'carryover-prompt'
  );
  const days = dailyShares(blind);
  for (const size of [1, 3, 6, 12]) {
    const change = changeInShare(days, size);
    if (change === null) continue;
    const key = `shares|${String(size).padStart(2)} days a side`;
    const unchanged = UNCHANGED.includes(learner.history);
    const gained = GAINS.includes(learner.history);
    add(counts, `${key}: rises 10 points with no gain`, learner.id, unchanged, change >= 10);
    add(counts, `${key}: misses a real gain`, learner.id, gained, change < 10);
  }
}

/** One microphone for a year of 450 recordings, by how much noise and voice level vary. */
function setupRow(sd: number): Part {
  const YEARS = 200;
  const years = (offset: number, moveDb: number) =>
    Array.from({ length: YEARS }, (_, i) => captures(sd * offset + i, 450, sd, moveDb));
  const still = years(10000, 0);
  const cells = (['any earlier', 'most earlier'] as const).flatMap((against) => {
    const changes = still.map((year) => setupChanges(year, against));
    const mean = changes.reduce((sum, n) => sum + n, 0) / YEARS;
    return [percent(changes.filter(Boolean).length, YEARS), mean.toFixed(1)];
  });
  // Found: reported by the third recording in the noisier room.
  const found = years(20000, 20).filter(
    (year) =>
      setupChanges(year.slice(0, 228), 'most earlier') >
      setupChanges(year.slice(0, 225), 'most earlier')
  );
  return {
    counts: {},
    filled: {},
    rows: [[`${sd} dB`, ...cells, percent(found.length, YEARS)]],
  };
}

async function runJobs(jobs: Job[]) {
  const parts: Part[] = [];
  let next = 0;
  const worker = async () => {
    while (next < jobs.length) {
      const index = next++;
      parts[index] = await new Promise<Part>((resolve, reject) => {
        const child = fork(fileURLToPath(import.meta.url), ['part']);
        child.once('message', (part) => resolve(part as Part));
        child.once('exit', (code) => code && reject(new Error(`Part ${index} failed.`)));
        child.send(jobs[index]);
      });
    }
  };
  await Promise.all(Array.from({ length: availableParallelism() }, worker));
  return parts;
}

function merge(parts: Part[]) {
  const counts: Counts = {};
  const filled: Part['filled'] = {};
  for (const part of parts) {
    for (const [key, value] of Object.entries(part.counts)) {
      const count = (counts[key] ??= {
        said: 0,
        wrong: 0,
        people: [],
        misled: [],
      });
      count.said += value.said;
      count.wrong += value.wrong;
      count.people.push(...value.people);
      count.misled.push(...value.misled);
    }
    for (const [key, values] of Object.entries(part.filled)) (filled[key] ??= []).push(...values);
  }
  return { counts, filled };
}

async function report() {
  const [total = 200, seed = 1, roomDb = SPREAD.noiseFloorDb] = process.argv.slice(2).map(Number);
  const jobs: Job[] = [];
  for (let from = 0; from < total; from += 10)
    jobs.push({ from, to: Math.min(total, from + 10), seed, roomDb });
  const setups = [1, 2, 3, 4, 5].map((setupDb) => ({ setupDb }));
  const parts = await runJobs([...jobs, ...setups]);
  const { counts, filled } = merge(parts);
  console.log(
    `${total} learners, seed ${seed}, room and level spread ${roomDb} dB, ${OPENED.length} visits each`
  );
  for (const [section, title] of Object.entries(SECTIONS)) {
    const rows = Object.entries(counts)
      .filter(([key]) => key.startsWith(section + '|'))
      .map(([key, c]): (string | number)[] => [
        key.slice(section.length + 1),
        c.said,
        percent(c.wrong, c.said),
        `${c.misled.length} of ${c.people.length}`,
      ]);
    if (section !== 'statements') rows.sort((a, b) => String(a[0]).localeCompare(String(b[0])));
    table(title, ['Case', 'Cases', 'Contradicted', 'Learners'], rows);
  }
  const names = Object.keys(counts).flatMap((key) =>
    key.startsWith('statements|') ? [key.slice('statements|'.length)] : []
  );
  table(
    'Contradicted, by history',
    ['Case', ...HISTORIES],
    names.map((name) => [
      name,
      ...HISTORIES.map((h) => {
        const c = counts[`${h}|${name}`];
        return c ? percent(c.wrong, c.said) : 'none';
      }),
    ])
  );
  table(
    'Chart height the dots of an unchanged voice cover after a year, mean',
    ['Chart', 'Height covered'],
    Object.entries(filled).map(([name, values]) => [
      name,
      percent(
        values.reduce((sum, v) => sum + v, 0),
        values.length
      ),
    ])
  );
  table(
    'A year on one microphone: 450 recordings, 200 years a row',
    [
      'Spread of noise and of level',
      'Years with a false change, today',
      'False changes a year, today',
      'Years with a false change, most-earlier rule',
      'False changes a year, most-earlier rule',
      'Room 20 dB noisier, found by the most-earlier rule',
    ],
    parts.flatMap((part) => part.rows)
  );
}

if (process.argv[2] === 'part')
  process.once('message', (job: Job) => {
    void (async () => {
      process.send!('setupDb' in job ? setupRow(job.setupDb) : await study(job));
      process.disconnect();
    })();
  });
else void report();
