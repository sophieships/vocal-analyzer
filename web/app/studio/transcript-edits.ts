import type { Contracts } from '../application/contracts';
import type { TypedWord } from '../application/operations';
import { errorMessage } from '../shared/dom-helpers';
import type { EditHooks } from './transcript-editing';
import type { TranscriptRows } from './transcript-rows';

/*
 * Editing the reading's words (TRANSCRIPT-EDITING.md): the open recording's stored edit, its
 * saves, and the re-analysis with the person's words. Every row the person leaves is saved at
 * once; nothing asks first and nothing re-analyzes on its own. "Re-analyze with your words" in
 * the Transcript header, or the head's Re-analyze, runs one re-analysis with the stored words,
 * the person's once they differ from Whisper's. The rows stay read only until it opens as the
 * new recording, or turn editable again when it does not run. In the browser build the analysis
 * runtime times the stored words, so the first edit asks for its download where it is not
 * installed.
 */

type EditedTranscript = Contracts['EditedTranscript'];

interface EditDeps {
  rows: TranscriptRows;
  /** Resolves true once the analysis runtime may time the words: at once where it is installed, else after the download the person agreed to. */
  runtimeAgreed(): Promise<boolean>;
  put(sessionId: string, words: TypedWord[]): Promise<EditedTranscript>;
  /** "Re-analyze with your words": the head's Re-analyze. */
  reanalyze(): void;
  problem(title: string, detail: string): void;
}

export function transcriptEdits(deps: EditDeps) {
  const editing = deps.rows.editing;
  const hooks = (id: string): EditHooks => ({
    begin: () => deps.runtimeAgreed(),
    async commit(words) {
      try {
        return await deps.put(id, words);
      } catch (error) {
        deps.problem('Couldn\'t save your words', errorMessage(error));
        return null;
      }
    },
    reanalyze: () => deps.reanalyze(),
  });

  return {
    /**
     * Opens recording `id`'s words for editing, with its stored edit, until `signal` aborts; call
     * before its report renders. The abort saves a row left open once.
     */
    open(id: string, edited: EditedTranscript | null | undefined, signal: AbortSignal) {
      editing.start(edited ?? null, hooks(id), signal);
    },
    /**
     * Settles the words for a re-analysis: saves a row left open, makes the rows read only and
     * resolves to the words the re-analysis uses, the person's once they differ from Whisper's;
     * null when a save failed.
     */
    settle: () => editing.settle(),
    /** The re-analysis started. */
    started: () => editing.started(),
    /** The re-analysis ended; one that did not run leaves the words editable. */
    ended: (ran: boolean) => editing.ended(ran),
  };
}
