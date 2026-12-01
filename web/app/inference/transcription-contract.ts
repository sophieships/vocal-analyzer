import { transcription_method_versions as methodVersions } from '../application/catalog.json';
import { validate, type Contracts } from '../application/contracts';

/** The pinned whisper.cpp candidate. No build enables it until it is qualified (`state`). */
export const TRANSCRIPTION_CANDIDATE = {
  backend: 'whisper.cpp',
  runtimeRevision: 'a8d002cfd879315632a579e73f0148d06959de36',
  model: 'tiny.en-q5_1',
  modelSha256: 'c77c5766f1cef09b6b7d47f21b546cbddd4157886b3b5d6d4f709e91e66c7c2b',
  modelBytes: 32_166_155,
  // Token timestamps split into words at word boundaries (engine/method_versions.py).
  methodVersion: methodVersions['whisper.cpp'],
  language: 'en',
  sampleRate: 16_000,
  maxSeconds: 30,
  maxWasmMemoryBytes: 1_073_741_824,
  state: 'unavailable',
  reason: 'quality_gate_pending',
} as const;

/** The transcript shape every backend produces (models/transcription.py `TranscriptResult`). */
export type Transcript = Contracts['Transcript'];

/** Why candidate inference stopped; a cancelled run rejects with an `AbortError` instead. */
export type TranscriptionFailureCode =
  | 'invalid_input'
  | 'model_mismatch'
  | 'load_failed'
  | 'invalid_output'
  | 'resource_limit'
  | 'runtime_error';

export type TranscriptionRequest =
  | { type: 'load'; model: Uint8Array; runtimeUrl: string }
  | { type: 'transcribe'; samples: Float32Array };

export type TranscriptionResponse =
  | { type: 'ready' }
  | { type: 'result'; result: Transcript }
  | { type: 'error'; code: TranscriptionFailureCode; message: string };

export class TranscriptionFailure extends Error {
  constructor(
    public readonly code: TranscriptionFailureCode,
    message: string
  ) {
    super(message);
    this.name = 'TranscriptionFailure';
  }
}

export function validateSpeechSamples(samples: Float32Array): void {
  if (!samples.length || samples.length > TRANSCRIPTION_CANDIDATE.maxSeconds * 16_000) {
    throw new TranscriptionFailure(
      'invalid_input',
      'Transcription candidate requires 0 < duration <= 30 seconds at 16000 Hz.'
    );
  }
  if (samples.some((value) => !Number.isFinite(value) || Math.abs(value) > 1)) {
    throw new TranscriptionFailure(
      'invalid_input',
      'Transcription requires finite normalized mono PCM.'
    );
  }
}

interface CandidateWord {
  text: string;
  start: number;
  end: number;
  confidence: null;
}

/** The candidate runtime's raw output as the shared transcript. Its timing gate is stricter
 * than the shared interval rule: each word has positive length, ends within `duration` and
 * starts no earlier than the previous word ended. The runtime gives no word confidence, so
 * every word's probability is left out (unknown). A word after the first that the runtime wrote
 * without a leading space joins the word before it, as in the installed app's
 * engine/transcript_cleanup.py `kept_words`. */
export function validateTranscription(value: unknown, duration: number): Transcript {
  const result = value as { text?: unknown; language?: unknown; words?: CandidateWord[] } | null;
  if (
    !result ||
    typeof result.text !== 'string' ||
    result.language !== 'en' ||
    !Array.isArray(result.words)
  ) {
    throw new TranscriptionFailure('invalid_output', 'Invalid structured Whisper result.');
  }
  let previousEnd = 0;
  const segments = result.words.map((word, i) => {
    if (
      !word ||
      typeof word.text !== 'string' ||
      !word.text.trim() ||
      !Number.isFinite(word.start) ||
      !Number.isFinite(word.end) ||
      word.start < previousEnd ||
      word.end <= word.start ||
      word.end > duration ||
      word.confidence !== null
    ) {
      throw new TranscriptionFailure(
        'invalid_output',
        `Whisper timing quality gate failed at ${JSON.stringify(word)} (previous end ${previousEnd}, duration ${duration}).`
      );
    }
    previousEnd = word.end;
    return {
      text: word.text.trim(),
      start: word.start,
      end: word.end,
      ...(i && !/^\s/.test(word.text) ? { joins_previous: true } : {}),
    };
  });
  return validate('Transcript', {
    full_text: result.text.trim(),
    segments,
    model_name: TRANSCRIPTION_CANDIDATE.model,
    backend_name: TRANSCRIPTION_CANDIDATE.backend,
    language: TRANSCRIPTION_CANDIDATE.language,
    method_version: TRANSCRIPTION_CANDIDATE.methodVersion,
    vowel_formants: [],
    non_speech_spans: [],
  });
}

export const BROWSER_ALIGNMENT_CAPABILITY = {
  state: 'unavailable',
  reason: 'phone_model_unavailable',
  backend: null,
  model: null,
  method: null,
  message:
    'Browser phoneme alignment has not passed the labeled-speech quality and resource gates.',
} as const;
