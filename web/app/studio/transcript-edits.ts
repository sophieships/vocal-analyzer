import type { Contracts } from '../application/contracts';
import type { TranscriptSource, TypedWord } from '../application/operations';
import { errorMessage } from '../shared/dom-helpers';
import { hasEdit } from './transcript-edit-logic';
import type { EditHooks } from './transcript-editing';
import type { TranscriptRows } from './transcript-rows';

/*
 * Editing the reading's words (TRANSCRIPT-EDITING.md): the open recording's stored edit, its
 * saves, and the re-analysis with the person's words. Every row the person leaves is saved at
 * once; nothing asks first and nothing re-analyzes on its own. "Re-analyze with your words" in
 * the Transcript header, or the head's Re-analyze, runs one re-analysis with the stored words,
 * the person's once they differ from Whisper's; the rows stay read only from then on, so a second
 * one cannot start from the same words. In the browser build the analysis runtime times the
 * stored words, so the first edit asks for its download where it is not installed.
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
  let open = false;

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

  /** Leaving the recording: a row left open is saved. */
  function leave() {
    if (!open) return;
    open = false;
    deps.rows.editing.leave();
    deps.rows.setEdit(null, null);
  }

  return {
    /** The recording the reading opens, with its stored edit; call before its report renders. */
    open(id: string | null, edited: EditedTranscript | null | undefined) {
      leave();
      open = id !== null;
      deps.rows.setEdit(edited ?? null, id !== null ? hooks(id) : null);
    },
    leave,
    /**
     * Ends editing for a re-analysis: saves a row left open, makes the rows read only and resolves
     * to the words the re-analysis uses, the person's once they differ from Whisper's; null when a
     * save failed.
     */
    async settle(): Promise<TranscriptSource | null> {
      if (!await deps.rows.editing.settle()) return null;
      open = false;
      return hasEdit(deps.rows.editing.edited) ? 'edited' : 'whisper';
    },
  };
}
