import type { Contracts } from '../application/contracts';
import type { TranscriptSource, TypedWord } from '../application/operations';
import { confirmSheet } from '../components/confirm-sheet';
import { errorMessage } from '../shared/dom-helpers';
import { setReanalyzeWords } from './reading';
import { hasEdit } from './transcript-edit-logic';
import type { EditHooks, TranscriptRows } from './transcript-rows';

/*
 * Editing the reading's words (TRANSCRIPT-EDITING.md): the open recording's edited
 * transcript, the prompt and the re-analysis it may ask for. The first pencil tap on a recording,
 * or the first after its last re-analysis (which is a new recording), asks once whether the
 * analysis should run again with the person's words. The batch is every row stored from then
 * until the reading closes or Re-analyze is pressed. Accepting runs one re-analysis with
 * `transcript_source=edited` when the reading closes after a stored edit; Re-analyze runs it at
 * once. Declining keeps the words as text; Re-analyze then uses them. Once a re-analysis of the
 * recording starts its rows stay read only, so a second one cannot start from the same words.
 * In the browser build the analysis runtime times the stored words, so a pencil tap first asks
 * for its download where it is not installed; "Not now" leaves the row closed and the prompt unasked.
 */

type EditedTranscript = Contracts['EditedTranscript'];

const PROMPT = {
  title: 'Use your words for the analysis?',
  body: 'When you finish editing, the measurements that depend on the words (per-vowel formants, the in-band share per phrase, '
    + 'the sibilant check) can run again with your transcript. The audio stays as it is.',
  confirmLabel: 'Re-analyze when I\'m done',
  cancelLabel: 'Keep as text',
};

interface EditDeps {
  rows: TranscriptRows;
  /** Resolves true once the analysis runtime may time the words: at once where it is installed, else after the download the person agreed to. */
  runtimeAgreed(): Promise<boolean>;
  put(sessionId: string, words: TypedWord[]): Promise<EditedTranscript>;
  /** Re-analyzes with the edited words after the reading closed; the reading stays closed. */
  rerun(sessionId: string): void;
  problem(title: string, detail: string): void;
}

export function transcriptEdits(deps: EditDeps) {
  let sessionId: string | null = null;
  let edited: EditedTranscript | null = null;
  // Each recording's answer to the prompt, by session id: true to re-analyze.
  const answers = new Map<string, boolean>();
  // An edit stored since the batch began.
  let stored = false;

  const save = async (id: string, words: TypedWord[]) => {
    try {
      const next = await deps.put(id, words);
      if (id === sessionId) {
        edited = next;
        setReanalyzeWords(hasEdit(edited));
      }
      return next;
    } catch (error) {
      deps.problem('Couldn\'t save your words', errorMessage(error));
      return null;
    }
  };

  const hooks = (id: string): EditHooks => ({
    async begin(opener) {
      if (!await deps.runtimeAgreed()) return false;
      if (!answers.has(id)) answers.set(id, await confirmSheet({ ...PROMPT, confirmKind: 'primary', dialog: true }, opener));
      return true;
    },
    async commit(words) {
      const next = await save(id, words);
      if (next) stored = true;
      return next;
    },
  });

  /** Ends the open recording's batch: a row left open is stored, and re-analyzed when the prompt was accepted. */
  function leave() {
    const id = sessionId;
    const words = deps.rows.takeOpenEdit();
    const accepted = id !== null && answers.get(id) === true;
    const pending = stored;
    sessionId = null;
    edited = null;
    stored = false;
    if (id === null || (!words && !pending)) return;
    if (!words) { if (accepted) deps.rerun(id); return; }
    void save(id, words).then(next => { if (next && accepted) deps.rerun(id); });
  }

  return {
    /** The recording the reading opens, with its stored edit; call before its report renders. */
    open(id: string | null, next: EditedTranscript | null | undefined) {
      leave();
      sessionId = id;
      edited = next ?? null;
      deps.rows.setEdit(edited, id !== null ? hooks(id) : null);
      setReanalyzeWords(hasEdit(edited));
    },
    leave,
    /**
     * Ends the batch for Re-analyze: stores a row left open, makes the rows read only and resolves
     * to the words the re-analysis uses, the person's once they differ from Whisper's; null when
     * the open row could not be stored, and the row stays open.
     */
    async settle(): Promise<TranscriptSource | null> {
      if (!await deps.rows.commitOpen()) return null;
      sessionId = null;
      stored = false;
      deps.rows.readOnly();
      return hasEdit(edited) ? 'edited' : 'whisper';
    },
  };
}
