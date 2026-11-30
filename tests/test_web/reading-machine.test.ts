import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import test from 'node:test';
import fc from 'fast-check';
import type { Contracts } from '../../web/app/application/contracts';
import type { QueueEvent, UploadEntry } from '../../web/app/upload-queue';
import type { ReadingHost } from '../../web/app/studio/reading-machine';

const { JSDOM } = createRequire(resolve(import.meta.dirname, '../web_golden/package.json'))(
  'jsdom'
);
const { window } = new JSDOM('<body></body>', { url: 'http://localhost/' });
Object.assign(globalThis, { window, document: window.document });

type Session = Contracts['Session'];
const IDS = ['a', 'b', 'c'] as const;

// What the person and the server do, in any order: open a recording, compare two, go back to
// the library or another page, press Re-analyze, delete, start an upload, open a row of the
// reading's words and type in it, leave the row, and answer any request the reading is waiting
// on, a save of the words among them.
type Op =
  | { type: 'open'; id: string }
  | { type: 'compare'; a: string; b: string }
  | { type: 'library' }
  | { type: 'away' }
  | { type: 'reanalyze'; id: string }
  | { type: 'delete'; id: string }
  | { type: 'upload' }
  | { type: 'type'; row: number; changed: boolean }
  | { type: 'leave' }
  | { type: 'answer'; pick: number; ok: boolean };

const id = fc.constantFrom(...IDS);
const op: fc.Arbitrary<Op> = fc.oneof(
  fc.record({ type: fc.constant('open' as const), id }),
  fc
    .record({ type: fc.constant('compare' as const), a: id, b: id })
    .filter((pair) => pair.a !== pair.b),
  fc.record({ type: fc.constant('library' as const) }),
  fc.record({ type: fc.constant('away' as const) }),
  fc.record({ type: fc.constant('reanalyze' as const), id }),
  fc.record({ type: fc.constant('delete' as const), id }),
  fc.record({ type: fc.constant('upload' as const) }),
  {
    arbitrary: fc.record({
      type: fc.constant('type' as const),
      row: fc.nat({ max: 2 }),
      changed: fc.boolean(),
    }),
    weight: 2,
  },
  fc.record({ type: fc.constant('leave' as const) }),
  {
    arbitrary: fc.record({
      type: fc.constant('answer' as const),
      pick: fc.nat(),
      ok: fc.boolean(),
    }),
    weight: 4,
  }
);

const flush = () => new Promise((done) => setTimeout(done, 0));

// The page around the machine: the URL, the audio attached, the reading drawn, the notices, the
// requests in flight. Each request waits until the sequence answers it.
type EditingModule = typeof import('../../web/app/studio/editing-machine');

function page({ editingMachine, settle }: EditingModule) {
  const waiting: { label: string; settle(ok: boolean): void }[] = [];
  function request<T>(label: string, value: () => T): Promise<T> {
    return new Promise((ok, fail) =>
      waiting.push({
        label,
        settle: (good) => (good ? ok(value()) : fail(new Error(label + ' failed'))),
      })
    );
  }
  const world = {
    url: 'recordings',
    route: null as ((target: string) => void) | null,
    attached: new Set<string>(),
    drawn: null as string | null,
    rerunNotices: new Set<HTMLElement>(),
    followNotices: new Set<HTMLElement>(),
    // Every job the queue followed, finished or not: a duplicate `done` or `failed` can arrive later.
    followed: [] as string[],
    entries: new Map<string, UploadEntry>(),
    listeners: new Set<(event: QueueEvent) => void>(),
    // What the reading shows when Re-analyze sends: the URL's recording, or a compared one.
    shows: (_sid: string) => true,
    reruns: [] as string[],
    // Re-analysis requests since the reading last had none running.
    started: 0,
    waiting,
    // The drawn recording's editing, and what its open row holds: null when it reads as typed before.
    editing: null as { sid: string; machine: ReturnType<EditingModule['editingMachine']> } | null,
    typed: null as string | null,
    edits: 0,
  };
  const session = (sid: string) =>
    ({ id: sid, filename: sid + '.wav', has_audio: true, result: {} }) as unknown as Session;
  const host: ReadingHost = {
    pending: () => request('pending', () => false),
    agreed: () => Promise.resolve(true),
    getSession: (sid) => request('session ' + sid, () => session(sid)),
    sessionAudio: (sid) => request('audio ' + sid, () => ({ url: sid, release() {} }) as never),
    view: {
      skeleton: () => {
        world.drawn = null;
      },
      clear: () => {
        world.drawn = null;
      },
      async render(sid, _session, signal) {
        world.drawn = sid;
        const machine = editingMachine(null, () =>
          request('save ' + sid, () => ({ words: [], whisper_words: [] }) as never).catch(
            () => null
          )
        );
        world.editing = { sid, machine };
        signal.addEventListener('abort', () => {
          if (world.drawn === sid) world.drawn = null;
          machine.dispatch({ type: 'close', text: world.typed });
          world.editing = null;
          world.typed = null;
        });
      },
      async attach(artifact, signal) {
        const sid = (artifact as unknown as { url: string }).url;
        world.attached.add(sid);
        signal.addEventListener('abort', () => world.attached.delete(sid));
      },
      unopened: () => {
        world.drawn = null;
      },
      unanalyzed: () => {
        world.drawn = null;
      },
      pending: () => {
        world.drawn = null;
      },
      compare: () => {
        world.drawn = null;
      },
    },
    words: {
      settle: () =>
        world.editing ? settle(world.editing.machine, world.typed) : Promise.resolve(null),
      started: () => world.editing?.machine.dispatch({ type: 'rerun-started' }),
      ended: (ran) => world.editing?.machine.dispatch({ type: 'rerun-ended', ran }),
    },
    runtimeAgreed: () => Promise.resolve(true),
    rerun: (sid) => (
      assert.ok(world.shows(sid), `re-analyzes ${sid} at #${world.url}`),
      (world.started += 1),
      request('rerun ' + sid, () => {
        world.reruns.push(sid);
        return 'n-' + sid + world.reruns.length;
      })
    ),
    jobs: {
      jobs: world.entries,
      subscribe(listener) {
        world.listeners.add(listener);
        return () => {
          world.listeners.delete(listener);
        };
      },
      adopt(jobId, name) {
        world.followed.push(jobId);
        world.entries.set(jobId, { filename: name, status: 'queued', hasJob: true, rowless: true });
      },
    },
    notices: {
      follow(name, verb) {
        const node = window.document.createElement('div');
        (verb === 'Re-analyzing' ? world.rerunNotices : world.followNotices).add(node);
        return node;
      },
      step() {},
      done(node) {
        world.rerunNotices.delete(node);
        world.followNotices.delete(node);
      },
      failed() {},
      problem() {},
    },
    name: (sid) => sid,
    navigate(target) {
      world.url = target;
      world.route?.(target);
    },
  };
  return { world, host };
}

// Sequences random runs seldom reach: a re-analysis whose request fails, whose job fails, and one
// that sends words a failed save left and then fails. Each opens "a" by answering its pending
// check, its session and its audio.
const OPENED: Op[] = [
  { type: 'open', id: 'a' },
  ...[0, 1, 2].map(() => ({ type: 'answer', pick: 0, ok: true }) as Op),
];
const EXAMPLES: Op[][] = [
  [...OPENED, { type: 'reanalyze', id: 'a' }, { type: 'answer', pick: 0, ok: false }],
  [
    ...OPENED,
    { type: 'reanalyze', id: 'a' },
    { type: 'answer', pick: 0, ok: true },
    { type: 'answer', pick: 0, ok: false },
  ],
  [
    ...OPENED,
    { type: 'type', row: 1, changed: true },
    { type: 'leave' },
    { type: 'answer', pick: 0, ok: false },
    { type: 'reanalyze', id: 'a' },
    { type: 'answer', pick: 0, ok: true },
    { type: 'answer', pick: 0, ok: false },
  ],
];

test('after any sequence, the reading, its URL, its audio and its re-analysis agree', async () => {
  const { readingMachine } = await import('../../web/app/studio/reading-machine');
  const editingModule = await import('../../web/app/studio/editing-machine');
  const { openRow } = editingModule;
  await fc.assert(
    fc.asyncProperty(fc.array(op, { maxLength: 25 }), async (ops) => {
      const { world, host } = page(editingModule);
      const machine = readingMachine(host);
      world.route = (target) => {
        const [, sid = null, , vs = null] = target.split('/');
        machine.dispatch({ type: 'route', id: sid, vs });
      };
      world.shows = (sid) =>
        world.url === 'recordings/' + sid ||
        world.url.split('/vs/').some((part) => part.endsWith('/' + sid) || part === sid);
      machine.subscribe((state) => {
        if (state.kind !== 'reanalyzing' && !(state.kind === 'comparing' && state.rerun))
          world.started = 0;
      });
      let upload = 0;
      for (const step of ops) {
        if (step.type === 'open') host.navigate('recordings/' + step.id, false);
        else if (step.type === 'compare') host.navigate(`recordings/${step.a}/vs/${step.b}`, false);
        else if (step.type === 'library') host.navigate('recordings', false);
        else if (step.type === 'away') {
          world.url = 'progress';
          machine.dispatch({ type: 'away' });
        } else if (step.type === 'reanalyze') machine.dispatch({ type: 'reanalyze', id: step.id });
        else if (step.type === 'delete') machine.dispatch({ type: 'deleted', id: step.id });
        else if (step.type === 'upload') {
          machine.dispatch({ type: 'close' });
          machine.dispatch({ type: 'follow', jobId: 'up' + ++upload, name: 'take' });
        } else if (step.type === 'type' || step.type === 'leave') {
          // The open row is left first; a row opens only where the words take the caret.
          const editing = world.editing?.machine;
          const open = editing ? openRow(editing.get()) : null;
          if (editing && open !== null)
            editing.dispatch({ type: 'leave-row', index: open, text: world.typed });
          if (editing && openRow(editing.get()) === null) world.typed = null;
          if (editing && step.type === 'type') {
            editing.dispatch({ type: 'open-row', index: step.row });
            if (openRow(editing.get()) === step.row)
              world.typed = step.changed ? 'words ' + ++world.edits : null;
          }
        } else {
          // Answer a request in flight, or finish a followed job.
          const jobs = world.followed;
          const pool = world.waiting.length + jobs.length;
          if (!pool) continue;
          const pick = step.pick % pool;
          if (pick < world.waiting.length) world.waiting.splice(pick, 1)[0].settle(step.ok);
          else {
            const jobId = jobs[pick - world.waiting.length];
            if (!step.ok)
              world.entries.set(jobId, {
                filename: jobId,
                status: 'error',
                code: 'ANALYSIS_FAILED',
                hasJob: true,
              });
            else world.entries.delete(jobId);
            const event: QueueEvent = step.ok
              ? { type: 'done', id: jobId }
              : { type: 'failed', id: jobId, name: jobId };
            for (const listener of [...world.listeners]) listener(event);
          }
        }
        await flush();

        const state = machine.get();
        const shown = 'id' in state ? state.id : null;
        // The recording on screen is the one the URL names, and Re-analyze acts on it.
        if (shown !== null && world.url !== 'progress')
          assert.equal(world.url, 'recordings/' + shown, `${state.kind} ${shown} at #${world.url}`);
        if (state.kind === 'library' || state.kind === 'following')
          assert.ok(
            world.url === 'recordings' || world.url === 'progress',
            `library at #${world.url}`
          );
        // Audio is attached only to the open recording.
        const playing =
          state.kind === 'open' || state.kind === 'reanalyzing'
            ? [state.id].filter((sid) => world.attached.has(sid))
            : [];
        assert.deepEqual(
          [...world.attached],
          playing,
          `audio ${[...world.attached]} in ${state.kind}`
        );
        // The reading drawn is the open recording's, or none.
        if (world.drawn !== null) assert.equal(world.drawn, shown);
        // A Re-analyzing notice shows only while that re-analysis is followed, one at a time.
        const following =
          state.kind === 'reanalyzing' || (state.kind === 'comparing' && state.rerun !== null);
        assert.ok(
          world.rerunNotices.size <= (following ? 1 : 0),
          `${world.rerunNotices.size} Re-analyzing notices in ${state.kind}`
        );
        // Pressing Re-analyze again while one runs starts no second one.
        assert.ok(world.started <= 1, `${world.started} re-analyses started at once`);
        // Only the followed upload's notice shows.
        assert.ok(
          world.followNotices.size <= (state.kind === 'following' ? 1 : 0),
          `${world.followNotices.size} upload notices in ${state.kind}`
        );
        // Editing belongs to the drawn recording, and in an open reading the words are read only
        // only while a re-analysis with them starts or runs.
        if (world.editing)
          assert.ok(
            world.drawn === world.editing.sid &&
              (state.kind === 'open' || state.kind === 'reanalyzing'),
            `editing ${world.editing.sid} in ${state.kind}`
          );
        const editing = world.editing?.machine.get();
        if (state.kind === 'open' && editing)
          assert.ok(
            editing.kind !== 'settling' && editing.kind !== 'readOnly',
            `${editing.kind} words in an open reading`
          );
      }
    }),
    { numRuns: 400, examples: EXAMPLES.map((ops) => [ops]) }
  );
});
