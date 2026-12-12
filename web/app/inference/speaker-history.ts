import { roundLikePython } from '../application/round';
import { ApplicationError } from '../application/contracts';
import { asPipelineEmbedding, compatibleSpeakerEmbedding } from './speaker-identity';
import type { SpeakerEmbedding } from './speaker-identity';
import type { BrowserSpeakerInference } from './speaker';

interface SettingsStore {
  getSetting<T>(key: string): Promise<T | undefined>;
  updateSetting<T>(key: string, updater: (value: T | undefined) => T): Promise<void>;
}
export interface SpeakerReference {
  name: string;
  created_at: string;
  source_sha256: string;
  speaker: SpeakerEmbedding;
}
export interface SpeakerSession {
  session_id: string;
  label: string;
  timestamp: string;
  speaker: SpeakerEmbedding;
}
const REFERENCES_KEY = 'speaker-references';
const SESSIONS_KEY = 'speaker-embeddings';
export class BrowserSpeakerHistory {
  constructor(
    private readonly store: SettingsStore,
    private readonly inference: BrowserSpeakerInference
  ) {}

  async listReferences(): Promise<{
    references: {
      name: string;
      created_at: string;
      embedding_model_name: string;
      embedding_model_version: string;
      compatible: boolean;
    }[];
  }> {
    return {
      references: (await this.references()).map((item) => ({
        name: item.name,
        created_at: item.created_at,
        embedding_model_name: item.speaker?.model_name ?? '',
        embedding_model_version: item.speaker?.model_version ?? '',
        compatible: compatibleSpeakerEmbedding(item.speaker),
      })),
    };
  }

  async enroll(file: File, name: string, signal?: AbortSignal): Promise<SpeakerReference> {
    const normalized = name.trim().toLowerCase();
    if (!/^[a-z0-9_-]{1,64}$/.test(normalized))
      throw new ApplicationError(
        'INVALID_REFERENCE_NAME',
        'Use 1–64 lowercase letters, digits, hyphens, or underscores.'
      );
    const speaker = await this.inference.infer(file, signal);
    const digest = await crypto.subtle.digest('SHA-256', await file.arrayBuffer());
    signal?.throwIfAborted();
    const reference: SpeakerReference = {
      name: normalized,
      created_at: new Date().toISOString(),
      speaker,
      source_sha256: Array.from(new Uint8Array(digest), (byte) =>
        byte.toString(16).padStart(2, '0')
      ).join(''),
    };
    await this.store.updateSetting<SpeakerReference[]>(REFERENCES_KEY, (previous) => [
      ...(previous ?? []).filter((item) => item.name !== normalized),
      reference,
    ]);
    return reference;
  }

  async deleteReference(name: string): Promise<void> {
    await this.store.updateSetting<SpeakerReference[]>(REFERENCES_KEY, (previous) =>
      (previous ?? []).filter((item) => item.name !== name)
    );
  }

  async reference(name: string): Promise<SpeakerEmbedding> {
    const reference = (await this.references()).find((item) => item.name === name);
    if (!reference)
      throw new ApplicationError('ENROLLMENT_NOT_FOUND', 'Speaker reference was not found.');
    asPipelineEmbedding(reference.speaker);
    return reference.speaker;
  }

  async saveSession(session: SpeakerSession): Promise<void> {
    asPipelineEmbedding(session.speaker);
    await this.store.updateSetting<SpeakerSession[]>(SESSIONS_KEY, (previous) => [
      ...(previous ?? []).filter((item) => item.session_id !== session.session_id),
      session,
    ]);
  }

  async deleteSession(id: string): Promise<void> {
    await this.store.updateSetting<SpeakerSession[]>(SESSIONS_KEY, (previous) =>
      (previous ?? []).filter((item) => item.session_id !== id)
    );
  }

  async trajectory(sessionIds: string[], referenceName = 'earliest') {
    const records = (await this.sessions()).filter((item) => sessionIds.includes(item.session_id));
    const compatible = records
      .filter((item) => compatibleSpeakerEmbedding(item.speaker))
      .sort(
        (a, b) => a.timestamp.localeCompare(b.timestamp) || a.session_id.localeCompare(b.session_id)
      );
    const unavailable_session_count = sessionIds.length - compatible.length;
    const reference =
      referenceName === 'earliest'
        ? compatible[0]
        : (await this.references()).find((item) => item.name === referenceName);
    if (!reference) return { reference: null, points: [], unavailable_session_count };
    const a = asPipelineEmbedding(reference.speaker)[0];
    const norm = Math.hypot(...a);
    return {
      reference: {
        kind:
          'session_id' in reference
            ? ('earliest_session' as const)
            : ('speaker_reference' as const),
        id: 'session_id' in reference ? reference.session_id : reference.name,
        label: 'session_id' in reference ? reference.label : reference.name,
        created_at: 'session_id' in reference ? reference.timestamp : reference.created_at,
        embedding_model_name: reference.speaker.model_name,
        embedding_model_version: reference.speaker.model_version,
        artifact_sha256: reference.speaker.artifact_sha256,
        preprocessing_id: reference.speaker.preprocessing_id,
      },
      points: compatible.map((item) => {
        const b = item.speaker.embedding;
        const dot = a.reduce((sum, value, i) => sum + value * b[i], 0);
        const cosine = dot / (norm * Math.hypot(...b));
        return {
          session_id: item.session_id,
          label: item.label,
          timestamp: item.timestamp,
          similarity: roundLikePython(Math.max(-1, Math.min(1, cosine)), 6),
        };
      }),
      unavailable_session_count,
    };
  }

  private async references(): Promise<SpeakerReference[]> {
    const records = await this.store.getSetting<SpeakerReference[]>(REFERENCES_KEY);
    if (records !== undefined && !Array.isArray(records))
      throw new ApplicationError('STORAGE_FAILURE', 'Malformed speaker reference history.');
    return records ?? [];
  }
  private async sessions(): Promise<SpeakerSession[]> {
    const records = await this.store.getSetting<SpeakerSession[]>(SESSIONS_KEY);
    if (records !== undefined && !Array.isArray(records))
      throw new ApplicationError('STORAGE_FAILURE', 'Malformed speaker session history.');
    return records ?? [];
  }
}
