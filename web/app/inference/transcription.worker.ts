import { TRANSCRIPTION_CANDIDATE, validateSpeechSamples, validateTranscription } from './transcription-contract';

interface WhisperModule {
  load(bytes: Uint8Array): boolean;
  release(): void;
  transcribe(samples: Float32Array): unknown;
}
let runtime: WhisperModule | undefined;
const worker = self as unknown as {
  onmessage: ((event: MessageEvent) => Promise<void>) | null;
  postMessage(message: unknown): void;
};
worker.onmessage = async ({ data }) => {
  try {
    if (data.type === 'load') {
      const bytes = new Uint8Array(data.model);
      const hash = Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', bytes)))
        .map((value) => value.toString(16).padStart(2, '0')).join('');
      if (hash !== TRANSCRIPTION_CANDIDATE.modelSha256 || bytes.length !== TRANSCRIPTION_CANDIDATE.modelBytes) {
        throw new Error('Model bytes do not match the pinned transcription candidate.');
      }
      const factory = (await import(/* @vite-ignore */ data.runtimeUrl)).default;
      runtime = await factory({ print: () => {}, printErr: () => {} });
      if (!runtime?.load(bytes)) throw new Error('Whisper model load failed.');
      worker.postMessage({ type: 'ready' });
    } else if (data.type === 'transcribe') {
      if (!runtime) throw new Error('Transcription model is not loaded.');
      validateSpeechSamples(data.samples);
      const result = validateTranscription(runtime.transcribe(data.samples), data.samples.length / 16_000);
      worker.postMessage({ type: 'result', result });
    } else {
      throw new Error('Unknown transcription worker request.');
    }
  } catch (error) {
    worker.postMessage({ type: 'error', message: error instanceof Error ? error.message : String(error) });
  }
};
