import { ApplicationError, type Contracts, type ErrorInfo } from '../application/contracts';
import type { AudioArtifact, TranscriptSource } from '../application/operations';
import { errorMessage } from '../shared/dom-helpers';
import type { uploadQueue } from '../upload-queue';
import { createMachine, type Effects } from '../shared/machine';
import { compareArg } from './compare-logic';

/*
 * What Recordings shows in the reading's place (READING-STATES.md), as one machine (ADR 0011):
 * the library, a recording opening, open, being re-analyzed, a Practice take's panel, a reading
 * that could not open, or a comparison. Every input is an event; the URL is one of them
 * (`route`), and every way of opening a recording navigates to `#recordings/<id>`. Each state's
 * effects end when it is left: the audio detaches, editing closes, the followed job's notice and
 * its subscription to the upload queue go. app.ts draws the page from the state.
 */

type Session = Contracts['Session'];
type Unopened = 'missing' | 'failed' | 'declined';

export type Reading =
  | { kind: 'library'; closed: boolean }
  // The library while an upload or a retry it started runs; it opens when the job finishes.
  | { kind: 'following'; jobId: string; name: string }
  | { kind: 'opening'; id: string; keep: boolean }
  | { kind: 'open'; id: string; session: Session; audio: 'loading' | 'ready' | 'missing' }
  | { kind: 'reanalyzing'; id: string; session: Session; jobId: string | null }
  | { kind: 'pending'; id: string }
  | { kind: 'unavailable'; id: string; why: Unopened; error: unknown }
  | { kind: 'unanalyzed'; id: string; session: Session }
  | { kind: 'comparing'; a: string; b: string; rerun: { id: string; jobId: string | null } | null };

export type ReadingEvent =
  // The Recordings URL: `id` null for the library, `vs` the other side of a comparison.
  | { type: 'route'; id: string | null; vs: string | null }
  // Another page shows: the reading stays for Back.
  | { type: 'away' }
  | { type: 'loaded'; session: Session }
  | { type: 'pending' }
  | { type: 'unopened'; why: Unopened; error: unknown }
  | { type: 'audio'; ok: boolean }
  | { type: 'reanalyze'; id: string }
  | { type: 'rerun-started'; jobId: string }
  | { type: 'rerun-failed' }
  | { type: 'follow'; jobId: string; name: string }
  | { type: 'job-failed' }
  | { type: 'compare-failed' }
  // The person closed the reading (Back, Close, the Empty state's Recordings), or deleted what it shows.
  | { type: 'close' }
  | { type: 'deleted'; id: string }
  // Present the reading again: the bands changed, Try again, or a pending take finished.
  | { type: 'reload' };

const LIBRARY: Reading = { kind: 'library', closed: false };

/** The recording the reading shows or opens, or null for the library and a comparison. */
export function openId(state: Reading): string | null {
  return 'id' in state ? state.id : null;
}

/** The job whose notice Cancel stops: a followed upload or retry, or a re-analysis. */
export function followedJob(state: Reading): string | null {
  switch (state.kind) {
    case 'following':
    case 'reanalyzing':
      return state.jobId;
    case 'comparing':
      return state.rerun?.jobId ?? null;
    case 'library':
    case 'opening':
    case 'open':
    case 'pending':
    case 'unavailable':
    case 'unanalyzed':
      return null;
    default: {
      const unhandled: never = state;
      void unhandled;
      return null;
    }
  }
}

/** Whether `id`'s reading, or a comparison of it, is what Recordings shows. */
export function shows(state: Reading, id: string) {
  return state.kind === 'comparing' ? state.a === id || state.b === id : openId(state) === id;
}

function step(state: Reading, event: ReadingEvent): Reading {
  switch (event.type) {
    case 'route': {
      const { id, vs } = event;
      if (id === null)
        return state.kind === 'library' || state.kind === 'following' ? state : LIBRARY;
      if (vs !== null) {
        return state.kind === 'comparing' && state.a === id && state.b === vs
          ? state
          : { kind: 'comparing', a: id, b: vs, rerun: null };
      }
      const same =
        ['opening', 'open', 'reanalyzing', 'pending'].includes(state.kind) && openId(state) === id;
      return same ? state : { kind: 'opening', id, keep: false };
    }
    case 'away':
      return state.kind === 'comparing' ? LIBRARY : state;
    case 'loaded':
      if (state.kind !== 'opening') return state;
      if (!event.session.result)
        return { kind: 'unanalyzed', id: state.id, session: event.session };
      return {
        kind: 'open',
        id: state.id,
        session: event.session,
        audio: event.session.has_audio === false ? 'missing' : 'loading',
      };
    case 'pending':
      return state.kind === 'opening' ? { kind: 'pending', id: state.id } : state;
    case 'unopened':
      return state.kind === 'opening'
        ? { kind: 'unavailable', id: state.id, why: event.why, error: event.error }
        : state;
    case 'audio':
      return state.kind === 'open' && state.audio === 'loading'
        ? { ...state, audio: event.ok ? 'ready' : 'missing' }
        : state;
    case 'reanalyze':
    case 'rerun-started':
    case 'rerun-failed':
      switch (state.kind) {
        case 'open':
          return event.type === 'reanalyze' && state.id === event.id && state.audio === 'ready'
            ? { kind: 'reanalyzing', id: state.id, session: state.session, jobId: null }
            : state;
        case 'reanalyzing':
          if (event.type === 'rerun-failed')
            return { kind: 'open', id: state.id, session: state.session, audio: 'ready' };
          return event.type === 'rerun-started' && state.jobId === null
            ? { ...state, jobId: event.jobId }
            : state;
        case 'comparing':
          switch (event.type) {
            case 'reanalyze':
              return !state.rerun && shows(state, event.id)
                ? { ...state, rerun: { id: event.id, jobId: null } }
                : state;
            case 'rerun-started':
              return state.rerun?.jobId === null
                ? { ...state, rerun: { ...state.rerun, jobId: event.jobId } }
                : state;
            case 'rerun-failed':
              return state.rerun ? { ...state, rerun: null } : state;
          }
          return state;
        case 'library':
        case 'following':
        case 'opening':
        case 'pending':
        case 'unavailable':
        case 'unanalyzed':
          return state;
        default: {
          const unhandled: never = state;
          return unhandled;
        }
      }
    case 'follow':
      return { kind: 'following', jobId: event.jobId, name: event.name };
    case 'job-failed':
      return state.kind === 'following' ? LIBRARY : state;
    case 'compare-failed':
      return state.kind === 'comparing' ? LIBRARY : state;
    case 'close':
      return state.kind === 'library' ? state : { kind: 'library', closed: true };
    case 'deleted':
      return shows(state, event.id) || (state.kind === 'following' && state.jobId === event.id)
        ? { kind: 'library', closed: true }
        : state;
    case 'reload':
      switch (state.kind) {
        case 'open':
        case 'unanalyzed':
          return { kind: 'opening', id: state.id, keep: true };
        case 'unavailable':
        case 'pending':
          return { kind: 'opening', id: state.id, keep: false };
        case 'library':
        case 'following':
        case 'opening':
        case 'reanalyzing':
        case 'comparing':
          return state;
        default: {
          const unhandled: never = state;
          return unhandled;
        }
      }
  }
}

/** Each state's effect scopes: the recording's audio and editing outlast its re-analysis. */
function scopes(state: Reading): string[] {
  switch (state.kind) {
    case 'library':
      return ['library'];
    case 'following':
      return ['follow ' + state.jobId];
    case 'open':
      return ['recording ' + state.id];
    case 'reanalyzing':
      return ['recording ' + state.id, 'rerun'];
    case 'comparing':
      return [
        'compare ' + state.a + ' ' + state.b,
        ...(state.rerun ? ['rerun ' + state.rerun.id] : []),
      ];
    case 'opening':
    case 'pending':
    case 'unanalyzed':
    case 'unavailable':
      return [state.kind + ' ' + state.id];
  }
}

/** What the reading's effects act on; app.ts passes the real ones and a test passes fakes. */
export interface ReadingHost {
  /** True when `id` is a Practice take still analyzing or failed, once the page adopted its jobs. */
  pending(id: string): Promise<boolean>;
  /** Asks before the analysis runtime downloads; false when declined, with the stand-in showing it. */
  agreed(id: string, signal: AbortSignal, again: () => void): Promise<boolean>;
  getSession(id: string): Promise<Session>;
  sessionAudio(id: string): Promise<AudioArtifact>;
  /** The view. `render` draws the reading with its editing open, and both close when `signal` aborts. */
  view: {
    skeleton(id: string): void;
    clear(): void;
    render(id: string, session: Session, signal: AbortSignal): Promise<void>;
    attach(artifact: AudioArtifact, signal: AbortSignal): Promise<void>;
    unopened(id: string, error: unknown, again: () => void, close: () => void): void;
    unanalyzed(id: string, session: Session, signal: AbortSignal): void;
    pending(id: string, signal: AbortSignal, reopen: () => void): void;
    compare(
      a: string,
      b: string,
      signal: AbortSignal,
      events: { failed(): void; reanalyze(id: string): void }
    ): void;
  };
  /**
   * The open recording's editing (transcript-edits.ts), told how a re-analysis with its words
   * goes: `settle` resolves to the words it uses, null when a save failed.
   */
  words: { settle(): Promise<TranscriptSource | null>; started(): void; ended(ran: boolean): void };
  /** The re-analysis: the runtime question and the request. */
  runtimeAgreed(): Promise<boolean>;
  rerun(id: string, words?: TranscriptSource): Promise<string>;
  /** The upload queue, which follows every job the page watches on its one event stream. */
  jobs: Pick<typeof uploadQueue, 'jobs' | 'subscribe' | 'adopt'>;
  notices: {
    follow(name: string, verb?: string): HTMLElement;
    step(progress: Pick<Contracts['JobProgress'], 'phase'> | string): void;
    done(node: HTMLElement): void;
    failed(jobId: string, error: Pick<ErrorInfo, 'code'> | undefined): void;
    problem(title: string, caption: string): void;
  };
  name(id: string): string;
  /** Sets the URL to `#<target>`; `replace` keeps the history entry. The route event follows. */
  navigate(target: string, replace: boolean): void;
}

// Follows `jobId`, named `name`, to its end under `signal` through the upload queue, which keeps
// following it after the signal aborts: its notice shows the queue's steps, and the notice and the
// subscription go when the signal aborts. `done` runs when it finishes; a failure shows the reason
// in the notice's place, named as the notice named the job, and then runs `failed`.
function follow(
  host: ReadingHost,
  jobId: string,
  name: string,
  node: HTMLElement,
  signal: AbortSignal,
  done: () => void,
  failed: () => void
) {
  const stop = host.jobs.subscribe((event) => {
    if (event.type === 'changed' || event.id !== jobId) return;
    const entry = host.jobs.jobs.get(jobId);
    if (event.type === 'progress' && entry) {
      // After a lost stream the queue asks the job's status before it follows the job again.
      host.notices.step(
        entry.checking
          ? 'Connection interrupted. Reconnecting…'
          : { phase: entry.phase ?? 'analyzing' }
      );
    } else if (event.type === 'done') done();
    else if (event.type === 'failed') {
      host.notices.failed(jobId, entry?.code ? { code: entry.code } : undefined);
      failed();
    }
  });
  signal.addEventListener(
    'abort',
    () => {
      stop();
      host.notices.done(node);
    },
    { once: true }
  );
  host.jobs.adopt(jobId, name, { row: false });
}

// A re-analysis of `id`: with the reading's words (`words` true), or Compare's. `done` opens its
// result. The reading's words turn read only while it starts and runs, and editable again when
// it does not run.
async function rerun(
  host: ReadingHost,
  id: string,
  words: boolean,
  { signal, dispatch }: Effects<ReadingEvent>,
  done: (jobId: string) => void
) {
  const failed = () => {
    if (words) host.words.ended(false);
    dispatch({ type: 'rerun-failed' });
  };
  const source = words ? await host.words.settle() : undefined;
  if (signal.aborted) return;
  if (source === null || !(await host.runtimeAgreed())) {
    failed();
    return;
  }
  if (signal.aborted) return;
  const name = host.name(id);
  const node = host.notices.follow(name, 'Re-analyzing');
  signal.addEventListener('abort', () => host.notices.done(node), { once: true });
  let jobId;
  try {
    jobId = await host.rerun(id, source);
  } catch (error) {
    if (signal.aborted) return;
    host.notices.done(node);
    host.notices.problem("Couldn't re-analyze " + name, errorMessage(error));
    failed();
    return;
  }
  if (signal.aborted) return;
  dispatch({ type: 'rerun-started', jobId });
  if (words) host.words.started();
  follow(
    host,
    jobId,
    name,
    node,
    signal,
    () => {
      if (words) host.words.ended(true);
      done(jobId);
    },
    failed
  );
}

async function opening(host: ReadingHost, id: string, { signal, dispatch }: Effects<ReadingEvent>) {
  try {
    if (await host.pending(id)) {
      dispatch({ type: 'pending' });
      return;
    }
    if (signal.aborted) return;
    // Download and open, pressed after Not now, opens the recording at its address again.
    if (!(await host.agreed(id, signal, () => host.navigate('recordings/' + id, true)))) {
      dispatch({ type: 'unopened', why: 'declined', error: null });
      return;
    }
    dispatch({ type: 'loaded', session: await host.getSession(id) });
  } catch (error) {
    dispatch({
      type: 'unopened',
      why: error instanceof ApplicationError && error.status === 404 ? 'missing' : 'failed',
      error,
    });
  }
}

async function attachAudio(
  host: ReadingHost,
  id: string,
  session: Session,
  { signal, dispatch }: Effects<ReadingEvent>
) {
  await host.view.render(id, session, signal);
  if (signal.aborted || session.has_audio === false) return;
  try {
    const artifact = await host.sessionAudio(id);
    if (signal.aborted) {
      artifact.release();
      return;
    }
    await host.view.attach(artifact, signal);
    dispatch({ type: 'audio', ok: true });
  } catch (error) {
    if (signal.aborted) return;
    dispatch({ type: 'audio', ok: false });
    host.notices.problem("Couldn't load the audio", errorMessage(error));
  }
}

function enter(host: ReadingHost) {
  return function enterScope(state: Reading, scope: string, effects: Effects<ReadingEvent>) {
    const { dispatch } = effects;
    const close = () => dispatch({ type: 'close' });
    if (scope === 'rerun' && state.kind === 'reanalyzing') {
      void rerun(host, state.id, true, effects, (jobId) =>
        host.navigate('recordings/' + jobId, true)
      );
      return;
    }
    if (state.kind === 'comparing' && state.rerun && scope.startsWith('rerun ')) {
      const { a, b } = state;
      const id = state.rerun.id;
      void rerun(host, id, false, effects, (jobId) =>
        host.navigate(compareArg(jobId, id === a ? b : a), false)
      );
      return;
    }
    switch (state.kind) {
      case 'library':
        host.view.clear();
        if (state.closed) host.navigate('recordings', true);
        return;
      case 'following': {
        host.view.clear();
        const node = host.notices.follow(state.name);
        follow(
          host,
          state.jobId,
          state.name,
          node,
          effects.signal,
          () => host.navigate('recordings/' + state.jobId, false),
          () => dispatch({ type: 'job-failed' })
        );
        return;
      }
      case 'opening':
        if (!state.keep) host.view.skeleton(state.id);
        void opening(host, state.id, effects);
        return;
      case 'open':
      case 'reanalyzing':
        void attachAudio(host, state.id, state.session, effects);
        return;
      case 'pending':
        host.view.pending(state.id, effects.signal, () => dispatch({ type: 'reload' }));
        return;
      case 'unavailable':
        if (state.why !== 'declined')
          host.view.unopened(state.id, state.error, () => dispatch({ type: 'reload' }), close);
        return;
      case 'unanalyzed':
        host.view.unanalyzed(state.id, state.session, effects.signal);
        return;
      case 'comparing':
        host.view.compare(state.a, state.b, effects.signal, {
          failed: () => dispatch({ type: 'compare-failed' }),
          reanalyze: (id) => dispatch({ type: 'reanalyze', id }),
        });
    }
  };
}

/** The reading's machine, starting at the library. */
export function readingMachine(host: ReadingHost) {
  return createMachine<Reading, ReadingEvent>({
    initial: LIBRARY,
    step,
    scopes,
    enter: enter(host),
  });
}
