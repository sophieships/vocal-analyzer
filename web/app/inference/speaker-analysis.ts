import { ApplicationError } from '../application/contracts';
import type { ErrorInfo } from '../application/contracts';
import type { BrowserContext } from '../application/browser';
import { setSpeakerVectorError } from '../storage/speaker-vector-errors';
import type { BrowserStore } from '../storage/store';
import type { AnalysisTask } from '../worker/scheduler';
import type { BrowserSpeakerInference } from './speaker';
import type { BrowserSpeakerHistory } from './speaker-history';
import {
  asPipelineEmbedding,
  compatibleSpeakerEmbedding,
  SPEAKER_IDENTITY,
} from './speaker-identity';
import type { SpeakerEmbedding } from './speaker-identity';

/**
 * The job's record of a speaker vector that could not be saved; the next similarity read recomputes it.
 * The message names only the error class, the same shape as the installed app's; the log keeps the error.
 */
const speakerVectorFailure = (error: unknown): ErrorInfo => ({
  code: 'speaker_vector_save_failed',
  message: `The speaker vector could not be saved (${error instanceof Error ? error.name : typeof error}).`,
});

/**
 * Adds the speaker embedding to each analysis and saves it to the speaker history with the session.
 * A failed save completes the job without the vector and records the failure (ADR 0007, point 5).
 */
export function speakerAnalysisHooks(
  speaker: BrowserSpeakerInference,
  history: BrowserSpeakerHistory
): Required<Pick<BrowserContext, 'beforeAnalysis' | 'saveSpeakerVector'>> {
  const embeddings = new WeakMap<AnalysisTask, SpeakerEmbedding>();
  return {
    beforeAnalysis: async (task, signal, journal) => {
      task.modelProvenance = [];
      const capability = await speaker.capability();
      task.speakerUnavailableReason =
        capability.state === 'incompatible'
          ? 'embedding_model_mismatch'
          : capability.state === 'failed'
            ? 'inference_failed'
            : 'model_not_installed';
      if (capability.state !== 'available') return task;
      try {
        // A checkpoint is optional. A failed cache write must not discard a usable vector.
        const saved = await journal?.load('speaker').catch(() => undefined);
        let embedding: SpeakerEmbedding;
        if (compatibleSpeakerEmbedding(saved?.payload)) embedding = saved.payload;
        else {
          embedding = await speaker.infer(task.file, signal);
          await journal?.save('speaker', { ...embedding }).catch(() => false);
        }
        signal.throwIfAborted();
        embeddings.set(task, embedding);
        task.speakerEmbedding = asPipelineEmbedding(embedding);
        task.modelProvenance = [
          {
            id: SPEAKER_IDENTITY.model_name,
            version: SPEAKER_IDENTITY.model_version,
            sha256: SPEAKER_IDENTITY.artifact_sha256,
          },
          {
            id: 'wespeaker-preprocessing',
            version: '1',
            sha256: SPEAKER_IDENTITY.preprocessing_id,
          },
        ];
        if (task.settings.speaker_reference && task.settings.speaker_similarity_method !== 'off') {
          task.referenceEmbedding = asPipelineEmbedding(
            await history.reference(task.settings.speaker_reference)
          );
        }
      } catch (error) {
        signal.throwIfAborted();
        embeddings.delete(task);
        task.speakerEmbedding = undefined;
        task.modelProvenance = [];
        task.speakerUnavailableReason =
          error instanceof ApplicationError && error.code === 'EMBEDDING_MODEL_MISMATCH'
            ? 'embedding_model_mismatch'
            : error instanceof ApplicationError && error.code === 'ENROLLMENT_NOT_FOUND'
              ? 'enrollment_not_found'
              : 'inference_failed';
      }
      return task;
    },
    saveSpeakerVector: async (session, task) => {
      const embedding = embeddings.get(task);
      if (!embedding) return null;
      try {
        await history.saveSession({
          session_id: session.id,
          label: session.label ?? session.filename ?? session.id,
          timestamp: session.timestamp,
          speaker: embedding,
        });
        return null;
      } catch (error) {
        console.error(`Could not save the speaker vector of session ${session.id}.`, error);
        return speakerVectorFailure(error);
      }
    },
  };
}

/**
 * Recomputes the speaker vector of each completed session whose save failed, from its stored
 * recording, and clears the job's recorded failure. A failed recomputation records its own error.
 */
export async function recomputeFailedSpeakerVectors(
  store: BrowserStore,
  speaker: Pick<BrowserSpeakerInference, 'capability' | 'infer'>,
  history: Pick<BrowserSpeakerHistory, 'saveSession'>
): Promise<void> {
  const failed = (await store.listJobs()).filter(
    (job) => job.status === 'done' && job.speaker_vector_error
  );
  if (!failed.length || (await speaker.capability()).state !== 'available') return;
  for (const job of failed) {
    try {
      const session = await store.getSession(job.id);
      const embedding = await speaker.infer(
        new File([await store.sessionAudio(job.id)], session.filename ?? 'recording.wav')
      );
      await history.saveSession({
        session_id: session.id,
        label: session.label ?? session.filename ?? session.id,
        timestamp: session.timestamp,
        speaker: embedding,
      });
      await setSpeakerVectorError(store, job.id, null);
    } catch (error) {
      console.warn(`Recomputing the speaker vector of session ${job.id} failed.`, error);
      await setSpeakerVectorError(store, job.id, speakerVectorFailure(error));
    }
  }
}
