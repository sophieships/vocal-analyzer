import { APP_CANCELED } from '../shared/cancellation';
import {
  TranscriptionFailure,
  validateSpeechSamples,
  type Transcript,
  type TranscriptionRequest,
  type TranscriptionResponse,
} from './transcription-contract';
import type { PackageLease } from '../packages/installer';
import { readPackageFile } from '../packages/files';

/** Experimental harness adapter; production capability stays quality-gated. */
export class BrowserTranscriptionCandidate {
  private worker?: Worker;
  private pending?: { reject(error: Error): void };
  private ready = false;
  private disposed = false;

  constructor(
    private readonly lease: Pick<PackageLease, 'manifest' | 'manifestUrl' | 'readAsset' | 'release'>
  ) {}

  async load(signal?: AbortSignal): Promise<void> {
    if (this.disposed)
      throw new Error('Transcription runtime is disposed. Acquire a new package lease.');
    if (this.worker) throw new Error('Transcription runtime is already loaded or loading.');
    const cancel = () => this.dispose();
    signal?.addEventListener('abort', cancel, { once: true });
    try {
      signal?.throwIfAborted();
      this.worker = new Worker(new URL('./transcription.worker.ts', import.meta.url), {
        type: 'module',
      });
      const model = await readPackageFile(this.lease, 'ggml-tiny.en-q5_1.bin');
      signal?.throwIfAborted();
      await this.request(
        {
          type: 'load',
          model,
          runtimeUrl: new URL('browser-speech.mjs', this.lease.manifestUrl).href,
        },
        signal
      );
      this.ready = true;
    } catch (error) {
      this.dispose();
      throw error;
    } finally {
      signal?.removeEventListener('abort', cancel);
    }
  }

  /** The recording's words in the shared transcript shape. A failure rejects with a
   * `TranscriptionFailure` carrying its code; cancelling through `signal` rejects with an
   * `AbortError`. */
  async transcribe(samples: Float32Array, signal?: AbortSignal): Promise<Transcript> {
    if (!this.ready)
      throw new TranscriptionFailure('load_failed', 'Transcription runtime is not ready.');
    validateSpeechSamples(samples);
    return (await this.request({ type: 'transcribe', samples }, signal)) as Transcript;
  }

  dispose(): void {
    if (this.disposed) return;
    this.disposed = true;
    this.ready = false;
    this.worker?.terminate();
    this.worker = undefined;
    this.pending?.reject(APP_CANCELED);
    this.pending = undefined;
    this.lease.release();
  }

  private request(message: TranscriptionRequest, signal?: AbortSignal): Promise<unknown> {
    if (this.pending) throw new Error('Transcription worker is busy.');
    signal?.throwIfAborted();
    return new Promise((resolve, reject) => {
      const worker = this.worker!;
      const cancel = () => this.dispose();
      const timer = setTimeout(() => {
        finish(
          new TranscriptionFailure(
            'resource_limit',
            'Transcription exceeded the five-minute resource limit.'
          )
        );
        this.dispose();
      }, 300_000);
      const finish = (error?: Error, result?: unknown) => {
        clearTimeout(timer);
        signal?.removeEventListener('abort', cancel);
        this.pending = undefined;
        if (error) reject(error);
        else resolve(result);
      };
      this.pending = { reject: (error) => finish(error) };
      signal?.addEventListener('abort', cancel, { once: true });
      worker.onmessage = ({ data }: MessageEvent<TranscriptionResponse>) => {
        if (data.type === 'error') {
          finish(new TranscriptionFailure(data.code, data.message));
          this.dispose();
        } else finish(undefined, data.type === 'result' ? data.result : undefined);
      };
      worker.onerror = (event) => {
        finish(new TranscriptionFailure('runtime_error', event.message));
        this.dispose();
      };
      worker.postMessage(message);
    });
  }
}
