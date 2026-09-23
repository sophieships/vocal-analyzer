export const TRANSCRIPTION_CANDIDATE = {
  backend: 'whisper.cpp',
  runtimeRevision: 'a8d002cfd879315632a579e73f0148d06959de36',
  model: 'tiny.en-q5_1',
  modelSha256: 'c77c5766f1cef09b6b7d47f21b546cbddd4157886b3b5d6d4f709e91e66c7c2b',
  modelBytes: 32_166_155,
  method: 'whisper-cpp-token-timestamps-split-on-word-v1',
  language: 'en',
  sampleRate: 16_000,
  maxSeconds: 30,
  maxWasmMemoryBytes: 1_073_741_824,
  state: 'unavailable',
  reason: 'quality_gate_pending',
} as const;

export interface TranscriptionCandidate {
  text: string;
  words: { text: string; start: number; end: number; confidence: null }[];
  language: 'en';
  provenance: typeof TRANSCRIPTION_CANDIDATE;
}

export function validateSpeechSamples(samples: Float32Array): void {
  if (!samples.length || samples.length > TRANSCRIPTION_CANDIDATE.maxSeconds * 16_000) {
    throw new RangeError('Transcription candidate requires 0 < duration <= 30 seconds at 16000 Hz.');
  }
  if (samples.some((value) => !Number.isFinite(value) || Math.abs(value) > 1)) {
    throw new RangeError('Transcription requires finite normalized mono PCM.');
  }
}

export function validateTranscription(value: unknown, duration: number): TranscriptionCandidate {
  const result = value as Partial<TranscriptionCandidate> | null;
  if (!result || typeof result.text !== 'string' || result.language !== 'en' || !Array.isArray(result.words)) {
    throw new Error('Invalid structured Whisper result.');
  }
  let previousEnd = 0;
  const words = result.words.map((word) => {
    if (!word || typeof word.text !== 'string' || !word.text.trim() ||
        !Number.isFinite(word.start) || !Number.isFinite(word.end) ||
        word.start < previousEnd || word.end <= word.start || word.end > duration ||
        word.confidence !== null) {
      throw new Error(`Whisper timing quality gate failed at ${JSON.stringify(word)} (previous end ${previousEnd}, duration ${duration}).`);
    }
    previousEnd = word.end;
    return { ...word, text: word.text.trim() };
  });
  return { text: result.text.trim(), words, language: 'en', provenance: TRANSCRIPTION_CANDIDATE };
}

export const BROWSER_ALIGNMENT_CAPABILITY = {
  state: 'unavailable',
  reason: 'phone_model_unavailable',
  backend: null,
  model: null,
  method: null,
  message: 'Browser phoneme alignment has not passed the labeled-speech quality and resource gates.',
} as const;
