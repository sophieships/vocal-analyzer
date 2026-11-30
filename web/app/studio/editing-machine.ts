import type { Contracts } from '../application/contracts';
import type { TranscriptSource } from '../application/operations';
import { createMachine } from '../shared/machine';
import { hasEdit } from './transcript-edit-logic';

/*
 * Correcting the open recording's words, as one machine (ADR 0011, TRANSCRIPT-EDITING.md): the
 * open reading starts it and closing the reading closes it. One row is open at a time; leaving
 * a changed row saves the whole transcript, and the rows draw from the stored words once nothing
 * is open and the last save landed. A re-analysis settles the words first: an open row is saved
 * while it stays open, and the words turn read only until the re-analysis opens as the new
 * recording, or become editable again when it does not run. transcript-editing.ts draws it.
 */

type EditedTranscript = Contracts['EditedTranscript'];

/** What every state carries. */
interface Words {
  // The latest stored edit, and the one the rows are drawn from.
  edited: EditedTranscript | null;
  drawn: EditedTranscript | null;
  // Rows corrected since the rows were drawn, by index; they read as typed until they draw again.
  typed: ReadonlyMap<number, string>;
  // "Show Whisper's words" is on; touch editing ("Edit") is on; the runtime may time the words.
  whisper: boolean;
  touch: boolean;
  agreed: boolean;
}

export type Editing = Words &
  (
    | { kind: 'idle' }
    | { kind: 'rowOpen'; index: number; failed: boolean }
    // A save in flight; `index` is the row open meanwhile. `again`: a row changed since it started,
    // so another save follows. `settle`: a re-analysis waits for it.
    | { kind: 'saving'; index: number | null; round: number; again: boolean; settle: boolean }
    // The last save failed: the typed words stay for the next save to carry.
    | { kind: 'saveFailed' }
    // Every save landed for a re-analysis, which has not started yet.
    | { kind: 'settling' }
    // A re-analysis with these words runs.
    | { kind: 'readOnly' }
    // The reading closed; `flush` saves the words left unsaved once.
    | { kind: 'closed'; flush: boolean }
  );

/**
 * `text` is the row's words as the person left them, null when they read as the row's own words.
 * `settle` and `close` carry the open row's, which they save first.
 */
export type EditingEvent =
  | { type: 'open-row'; index: number }
  | { type: 'leave-row'; index: number; text: string | null }
  | { type: 'saved'; edited: EditedTranscript }
  | { type: 'save-failed' }
  | { type: 'settle'; text: string | null }
  | { type: 'rerun-started' }
  | { type: 'rerun-ended'; ran: boolean }
  | { type: 'toggle-touch' }
  | { type: 'swap-words' }
  | { type: 'close'; text: string | null };

/** Whether the person may correct the words: a click places the caret and Enter opens a row. */
export function editable(state: Editing) {
  return (
    state.kind === 'idle' ||
    state.kind === 'rowOpen' ||
    state.kind === 'saveFailed' ||
    (state.kind === 'saving' && !state.settle)
  );
}

/** The row open as a text box, or null. */
export function openRow(state: Editing): number | null {
  return state.kind === 'rowOpen' || state.kind === 'saving' ? state.index : null;
}

function words({ edited, drawn, typed, whisper, touch, agreed }: Editing): Words {
  return { edited, drawn, typed, whisper, touch, agreed };
}

// Nothing open, nothing in flight and the last save landed: the rows draw from the stored words.
function rest(state: Editing, kind: 'idle' | 'settling' = 'idle'): Editing {
  return {
    ...words(state),
    kind,
    typed: new Map(),
    drawn: state.edited,
    touch: kind === 'idle' && state.touch,
  };
}

function typedWith(typed: ReadonlyMap<number, string>, index: number, text: string | null) {
  const next = new Map(typed);
  if (text === null) next.delete(index);
  else next.set(index, text);
  return next;
}

// Saves the words with `typed`, keeping row `index` open; a save in flight is followed by another.
function save(
  state: Editing,
  index: number | null,
  typed: ReadonlyMap<number, string>,
  settle: boolean
): Editing {
  if (state.kind === 'saving')
    return { ...state, index, typed, again: true, settle: state.settle || settle };
  return { ...words(state), typed, kind: 'saving', index, round: 0, again: false, settle };
}

// Applies the open row's `text`: the typed words, and whether they changed.
function leaving(state: Editing, index: number, text: string | null) {
  const typed = typedWith(state.typed, index, text);
  return { typed, changed: typed.get(index) !== state.typed.get(index) };
}

function step(state: Editing, event: EditingEvent): Editing {
  const open = openRow(state);
  switch (event.type) {
    case 'open-row':
      if (!editable(state) || state.whisper || open !== null) return state;
      if (state.kind === 'saving') return { ...state, index: event.index, agreed: true };
      return {
        ...words(state),
        kind: 'rowOpen',
        index: event.index,
        failed: state.kind === 'saveFailed',
        agreed: true,
      };
    case 'leave-row': {
      if (!editable(state)) return state;
      const { typed, changed } = leaving(state, event.index, event.text);
      const still = open === event.index ? null : open;
      if (changed) return save(state, still, typed, false);
      if (state.kind === 'saving') return { ...state, index: still };
      if (state.kind !== 'rowOpen' || still !== null) return state;
      return state.failed ? { ...words(state), kind: 'saveFailed' } : rest(state);
    }
    case 'saved': {
      if (state.kind !== 'saving') return state;
      const landed = { ...state, edited: event.edited };
      if (state.again) return { ...landed, round: state.round + 1, again: false };
      if (state.settle) return rest(landed, 'settling');
      return state.index === null
        ? rest(landed)
        : { ...words(landed), kind: 'rowOpen', index: state.index, failed: false };
    }
    case 'save-failed':
      if (state.kind !== 'saving') return state;
      if (state.again) return { ...state, round: state.round + 1, again: false };
      return state.index === null
        ? { ...words(state), kind: 'saveFailed' }
        : { ...words(state), kind: 'rowOpen', index: state.index, failed: true };
    case 'settle':
      switch (state.kind) {
        case 'idle':
          return rest(state, 'settling');
        case 'saveFailed':
          return save(state, null, state.typed, true);
        case 'rowOpen': {
          const { typed, changed } = leaving(state, state.index, event.text);
          return changed || state.failed
            ? save(state, state.index, typed, true)
            : rest(state, 'settling');
        }
        case 'saving': {
          if (state.settle) return state;
          if (state.index === null) return { ...state, settle: true };
          const { typed, changed } = leaving(state, state.index, event.text);
          return { ...state, typed, again: state.again || changed, settle: true };
        }
        case 'closed':
        case 'readOnly':
        case 'settling':
          return state;
      }
    case 'rerun-started':
      return state.kind === 'settling' ? { ...words(state), kind: 'readOnly' } : state;
    case 'rerun-ended':
      return !event.ran && (state.kind === 'settling' || state.kind === 'readOnly')
        ? rest(state)
        : state;
    case 'toggle-touch':
      if (!editable(state) || open !== null) return state;
      return state.touch
        ? { ...state, touch: false }
        : { ...state, touch: true, whisper: false, agreed: true };
    case 'swap-words':
      return state.kind === 'closed' || open !== null
        ? state
        : { ...state, whisper: !state.whisper };
    case 'close': {
      if (state.kind === 'closed') return state;
      const { typed, changed } =
        open !== null ? leaving(state, open, event.text) : { typed: state.typed, changed: false };
      const unsaved =
        state.kind === 'saveFailed' ||
        (state.kind === 'rowOpen' && state.failed) ||
        (state.kind === 'saving' && state.again);
      return { ...words(state), typed, kind: 'closed', flush: changed || unsaved };
    }
  }
}

/** A save runs while saving; a closing reading's last save runs once. */
function scopes(state: Editing): string[] {
  switch (state.kind) {
    case 'saving':
      return ['save ' + state.round];
    case 'closed':
      return state.flush ? ['flush'] : [];
    case 'idle':
    case 'rowOpen':
    case 'saveFailed':
    case 'settling':
    case 'readOnly':
      return [];
    default: {
      const unhandled: never = state;
      void unhandled;
      return [];
    }
  }
}

/**
 * The open recording's editing, starting from its stored edit. `commit` stores the whole
 * transcript with the state's typed rows and resolves to the stored edit, or null when storing
 * failed and was reported.
 */
export function editingMachine(
  edited: EditedTranscript | null,
  commit: (state: Editing) => Promise<EditedTranscript | null>
) {
  return createMachine<Editing, EditingEvent>({
    initial: {
      kind: 'idle',
      edited,
      drawn: edited,
      typed: new Map(),
      whisper: false,
      touch: false,
      agreed: false,
    },
    step,
    scopes,
    enter(state, scope, { dispatch }) {
      const stored = commit(state);
      if (scope !== 'flush')
        void stored.then((edit) =>
          dispatch(edit ? { type: 'saved', edited: edit } : { type: 'save-failed' })
        );
    },
  });
}

type EditingMachine = ReturnType<typeof editingMachine>;

/**
 * Settles the words for a re-analysis, saving the open row (`text`) and any failed save first.
 * Resolves to the words the re-analysis uses once every save landed, the person's once they
 * differ from Whisper's; null when a save failed and nothing may run.
 */
export function settle(
  machine: EditingMachine,
  text: string | null
): Promise<TranscriptSource | null> {
  return new Promise((resolve) => {
    const check = (state: Editing) => {
      if (state.kind === 'saving' && state.settle) return;
      stop();
      resolve(state.kind === 'settling' ? (hasEdit(state.edited) ? 'edited' : 'whisper') : null);
    };
    const stop = machine.subscribe(check);
    machine.dispatch({ type: 'settle', text });
    check(machine.get());
  });
}
