import {
  TRANSCRIPTION_CANDIDATE,
  TranscriptionFailure,
  validateSpeechSamples,
  validateTranscription,
  type TranscriptionRequest,
  type TranscriptionResponse,
} from './transcription-contract';

interface WhisperModule {
  load(bytes: Uint8Array): boolean;
  release(): void;
  transcribe(samples: Float32Array): unknown;
}
let runtime: WhisperModule | undefined;
// eslint-disable-next-line no-restricted-syntax -- dedicated worker global scope boundary
const worker = self as unknown as {
  onmessage: ((event: MessageEvent<TranscriptionRequest>) => Promise<void>) | null;
  postMessage(message: TranscriptionResponse): void;
};
worker.onmessage = async ({ data }) => {
  try {
    if (data.type === 'load') {
      const bytes = new Uint8Array(data.model);
      const hash = Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', bytes)))
        .map((value) => value.toString(16).padStart(2, '0'))
        .join('');
      if (
        hash !== TRANSCRIPTION_CANDIDATE.modelSha256 ||
        bytes.length !== TRANSCRIPTION_CANDIDATE.modelBytes
      ) {
        throw new TranscriptionFailure(
          'model_mismatch',
          'Model bytes do not match the pinned transcription candidate.'
        );
      }
      const { default: factory } = (await import(/* @vite-ignore */ data.runtimeUrl)) as {
        default: (options: { print(): void; printErr(): void }) => Promise<WhisperModule>;
      };
      runtime = await factory({ print: () => {}, printErr: () => {} });
      if (!runtime?.load(bytes))
        throw new TranscriptionFailure('load_failed', 'Whisper model load failed.');
      worker.postMessage({ type: 'ready' });
    } else if (data.type === 'transcribe') {
      if (!runtime)
        throw new TranscriptionFailure('load_failed', 'Transcription model is not loaded.');
      validateSpeechSamples(data.samples);
      const result = validateTranscription(
        runtime.transcribe(data.samples),
        data.samples.length / 16_000
      );
      worker.postMessage({ type: 'result', result });
    } else {
      throw new TranscriptionFailure('invalid_input', 'Unknown transcription worker request.');
    }
  } catch (error) {
    worker.postMessage({
      type: 'error',
      code: error instanceof TranscriptionFailure ? error.code : 'runtime_error',
      message: error instanceof Error ? error.message : String(error),
    });
  }
};
