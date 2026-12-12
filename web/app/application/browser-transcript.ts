/*
 * Editing the transcript in the browser build, as the installed app's PUT /sessions/{id}/transcript
 * and rerun with transcript_source "edited" do. A save stores the words the worker times.
 * A re-analysis with the person's words analyses the edit its source session holds when
 * the job runs, and the carried edit names that job as its consumer.
 */
import { ApplicationError } from './contracts';
import type { AnalysisReport, Contracts } from './contracts';
import type { TypedWord } from './operations';
import type { BrowserStore } from '../storage/store';
import type { EditConsumer } from '../storage/session-delete';
import type { StoredSession } from '../storage/types';
import type { TranscriptEditInput } from '../worker/scheduler';

type EditedTranscript = Contracts['EditedTranscript'];

/** The route's 422 for a re-analysis with edited words of a recording that has none. */
export const noEditedTranscript = () =>
  new ApplicationError(
    'validation_failed',
    'This recording has no edited transcript to analyze with.',
    422
  );

export async function saveTranscriptEdit(
  store: BrowserStore,
  edit: (input: TranscriptEditInput) => Promise<EditedTranscript>,
  id: string,
  words: TypedWord[]
): Promise<EditedTranscript> {
  const { session, editedTranscript } = await store.getSessionRecord(id);
  const errors: string[] = [];
  if (words.length > 20_000)
    errors.push(
      `words: List should have at most 20000 items after validation, not ${words.length}`
    );
  for (const [i, word] of words.entries()) {
    for (const key of ['start', 'end'] as const)
      if (word[key] != null && !Number.isFinite(word[key]))
        errors.push(`words.${i}.${key}: Input should be a finite number`);
    if ((word.start == null) !== (word.end == null))
      errors.push(`words.${i}: a word's start and end are given together or not at all`);
    else if (word.start != null && word.end != null && word.start > word.end)
      errors.push(`words.${i}: a word's start must not be after its end`);
  }
  if (errors.length) throw new ApplicationError('validation_failed', errors.join('; '), 422);
  const edited = await edit({
    previous: editedTranscript ?? null,
    result: session.result ?? null,
    words,
  });
  await store.putEditedTranscript(id, edited);
  return edited;
}

/**
 * The edited transcript a claimed job analyses: none unless its input names `transcript_source`
 * "edited", then the one the session it re-runs holds now; the route's 422 when that has none.
 */
export async function editToAnalyze(
  store: BrowserStore,
  job: Contracts['Job'],
  rerunOf: string | null | undefined
): Promise<EditedTranscript | undefined> {
  if (job.input?.transcript_source !== 'edited') return undefined;
  const source = rerunOf ? await store.read<StoredSession>('sessions', rerunOf) : undefined;
  if (!source?.editedTranscript) throw noEditedTranscript();
  return source.editedTranscript;
}

/**
 * The consumer job `jobId` writes into the edit it carries: the transcript_edit method version its
 * report's provenance names (the pipeline writes it for an analysis with edited words), the job,
 * and `at`, when it took the words.
 */
export function editConsumer(jobId: string, report: AnalysisReport, at: string): EditConsumer {
  const version = report.provenance?.method_versions.transcript_edit;
  if (!version)
    throw new ApplicationError(
      'CONTRACT_INVALID',
      'An analysis with edited words must name its transcript_edit method version.'
    );
  return { method_version: version, job_id: jobId, at };
}
