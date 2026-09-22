import { ApplicationError } from '../application/contracts';
import type { BrowserContext } from '../application/browser';
import type { AnalysisTask } from '../worker/scheduler';
import type { BrowserSpeakerInference } from './speaker';
import type { BrowserSpeakerHistory } from './speaker-history';
import { asPipelineEmbedding, SPEAKER_IDENTITY } from './speaker-identity';
import type { SpeakerEmbedding } from './speaker-identity';

/** Adds the speaker embedding to each analysis and saves it to the speaker history with the session. */
export function speakerAnalysisHooks(speaker: BrowserSpeakerInference, history: BrowserSpeakerHistory): Required<Pick<BrowserContext, 'beforeAnalysis' | 'beforeSessionSaved'>> {
  const embeddings = new WeakMap<AnalysisTask, SpeakerEmbedding>();
  return {
    beforeAnalysis: async (task, signal) => {
      task.modelProvenance = [];
      const capability = await speaker.capability();
      task.speakerUnavailableReason = capability.state === 'incompatible' ? 'embedding_model_mismatch' :
        capability.state === 'failed' ? 'inference_failed' : 'model_not_installed';
      if (capability.state !== 'available') return task;
      try {
        const embedding = await speaker.infer(task.file, signal);
        embeddings.set(task, embedding);
        task.speakerEmbedding = asPipelineEmbedding(embedding);
        task.modelProvenance = [
          { id: SPEAKER_IDENTITY.model_name, version: SPEAKER_IDENTITY.model_version, sha256: SPEAKER_IDENTITY.artifact_sha256 },
          { id: 'wespeaker-preprocessing', version: '1', sha256: SPEAKER_IDENTITY.preprocessing_id },
        ];
        if (task.settings.speaker_reference && task.settings.speaker_similarity_method !== 'off') {
          task.referenceEmbedding = asPipelineEmbedding(await history.reference(task.settings.speaker_reference));
        }
      } catch (error) {
        signal.throwIfAborted();
        embeddings.delete(task);
        task.speakerEmbedding = undefined;
        task.modelProvenance = [];
        task.speakerUnavailableReason = error instanceof ApplicationError && error.code === 'EMBEDDING_MODEL_MISMATCH'
          ? 'embedding_model_mismatch' : error instanceof ApplicationError && error.code === 'ENROLLMENT_NOT_FOUND'
            ? 'enrollment_not_found' : 'inference_failed';
      }
      return task;
    },
    beforeSessionSaved: async (session, task) => {
      const embedding = embeddings.get(task);
      if (embedding) await history.saveSession({ session_id: session.id, label: session.label ?? session.filename ?? session.id, timestamp: session.timestamp, speaker: embedding });
    },
  };
}
