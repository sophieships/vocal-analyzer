// The sample recording (LIBRARY.md "Sample recording"): three CMU ARCTIC sentences and their reading,
// stored with the app by scripts/make_sample_recording.py, presented against the feminine reference.
// It opens with no microphone, no file and no analyzer, in both builds. Opening it lists it in
// Recordings in this browser until it is deleted; it is never saved as a session, so Progress,
// Practice and backups never see it.
import type { Contracts } from '../application/contracts';
import type { SessionSummary } from '../application/generated';
import {
  audioArtifact,
  type AudioArtifact,
  type ApplicationOperations,
} from '../application/operations';
import { summaryOf } from '../storage/types';
import { readViewState, writeViewState } from '../shared/view-storage';

export const SAMPLE_ID = 'sample';
export const SAMPLE_ROUTE = `recordings/${SAMPLE_ID}` as const;
/** When this browser first opened the sample, while it is listed. */
const LISTED_KEY = 'va-sample-listed';
// Resolved when the sample is opened: a page that never opens it loads this module without an address to resolve against.
const readingUrl = () => new URL('../sample/reading.json', import.meta.url).href;
const audioUrl = () => new URL('../sample/sample.wav', import.meta.url).href;

export const isSample = (id: string | null | undefined) => id === SAMPLE_ID;

let reading: Promise<Contracts['AnalysisReport']> | null = null;

function session(listedAt: string, result: Contracts['AnalysisReport']): Contracts['Session'] {
  return {
    id: SAMPLE_ID,
    label: 'Sample recording',
    filename: 'sample.wav',
    timestamp: listedAt,
    has_audio: true,
    result,
    edited_transcript: null,
  };
}

/** The sample as a saved recording; opening it lists it. */
async function sampleSession() {
  reading ??= fetch(readingUrl())
    .then((response) => {
      if (!response.ok)
        throw new Error(`The sample recording did not load (HTTP ${response.status}).`);
      return response.json();
    })
    .catch((error) => {
      reading = null;
      throw error;
    });
  const result = await reading;
  let listedAt = readViewState(LISTED_KEY);
  if (!listedAt) writeViewState(LISTED_KEY, (listedAt = new Date().toISOString()));
  return session(listedAt, result);
}

/** The library's row for the sample, or null when this browser does not list it. */
export async function sampleSummary(): Promise<SessionSummary | null> {
  return readViewState(LISTED_KEY) ? summaryOf(await sampleSession()).summary : null;
}

// The bundled file plays from its own address, so there is nothing to release.
// A blob, as the browser build plays every recording: a static server without range requests
// gives the player an unknown duration.
async function sampleAudio(signal?: AbortSignal): Promise<AudioArtifact> {
  const response = await fetch(audioUrl(), { signal });
  if (!response.ok)
    throw new Error(`The sample recording's audio did not load (HTTP ${response.status}).`);
  return audioArtifact(await response.blob());
}

/**
 * `operations` with the sample's reading, audio and delete answered here, so the reading, Compare
 * and a row's delete treat it as any recording; the session list stays the application's.
 */
export function withSampleRecording(operations: ApplicationOperations): ApplicationOperations {
  return {
    ...operations,
    getSession: (id) => (isSample(id) ? sampleSession() : operations.getSession(id)),
    sessionAudio: (id, signal) =>
      isSample(id) ? sampleAudio(signal) : operations.sessionAudio(id, signal),
    deleteSession: async (id) => {
      if (isSample(id)) writeViewState(LISTED_KEY, '');
      else await operations.deleteSession(id);
    },
  };
}
