import { APP_CANCELED } from '../shared/cancellation';
import { ApplicationError } from '../application/contracts';
import { readPackageFile } from '../packages/files';
import type { PackageManifest } from '../packages/manifest';
import {
  asPipelineEmbedding,
  compatibleSpeakerEmbedding,
  SPEAKER_IDENTITY,
  SPEAKER_MODEL_FILE,
  SPEAKER_MODULE_FILE,
  SPEAKER_PACKAGE_ID,
  SPEAKER_RUNTIME_HASHES,
  SPEAKER_RUNTIME_VERSION,
  SPEAKER_WASM_FILE,
} from './speaker-identity';
import type { SpeakerEmbedding } from './speaker-identity';

interface WorkerPort {
  postMessage(message: unknown, transfer?: Transferable[]): void;
  terminate(): void;
  onmessage: ((event: MessageEvent<unknown>) => void) | null;
  onerror: ((event: ErrorEvent) => void) | null;
  onmessageerror: ((event: MessageEvent<unknown>) => void) | null;
}
interface PackageLease {
  manifest: PackageManifest;
  readAsset(path: string): Promise<Uint8Array>;
  release(): void;
}
export interface SpeakerDependencies {
  packages: {
    status(id: string): Promise<{ manifest: unknown } | null>;
    acquire(id: string): Promise<PackageLease>;
    remove(id: string): Promise<void>;
  };
  runtime: { reserveLive(signal?: AbortSignal): Promise<{ worker: WorkerPort; release(): void }> };
  manifestUrl: string;
  expectedApplicationSha256?: string;
  createWorker?: () => WorkerPort;
}
export type SpeakerCapability = {
  state: 'uninstalled' | 'incompatible' | 'unsupported' | 'failed' | 'available';
  reason?: string;
};
export class BrowserSpeakerInference {
  private active = new Map<AbortController, Promise<void>>();
  private failure?: string;
  constructor(private readonly dependencies: SpeakerDependencies) {}

  async capability(): Promise<SpeakerCapability> {
    if (typeof WebAssembly !== 'object' || typeof Worker === 'undefined')
      return { state: 'unsupported' };
    try {
      const installed = await this.dependencies.packages.status(SPEAKER_PACKAGE_ID);
      if (!installed) return { state: 'uninstalled' };
      try {
        this.validatePackage(installed.manifest);
      } catch (error) {
        return { state: 'incompatible', reason: String(error) };
      }
      return this.failure ? { state: 'failed', reason: this.failure } : { state: 'available' };
    } catch (error) {
      return { state: 'failed', reason: String(error) };
    }
  }

  async infer(file: File, signal?: AbortSignal): Promise<SpeakerEmbedding> {
    signal?.throwIfAborted();
    const controller = new AbortController();
    const abort = () => controller.abort(signal?.reason);
    signal?.addEventListener('abort', abort, { once: true });
    let finished!: () => void;
    this.active.set(
      controller,
      new Promise((resolve) => {
        finished = resolve;
      })
    );
    let packageLease: PackageLease | undefined;
    let runtimeLease:
      | Awaited<ReturnType<SpeakerDependencies['runtime']['reserveLive']>>
      | undefined;
    let worker: WorkerPort | undefined;
    try {
      // An absent package is not a failure of the package: installing it makes the model available.
      if (!(await this.fromPackage(() => this.dependencies.packages.status(SPEAKER_PACKAGE_ID)))) {
        throw new ApplicationError(
          'MODEL_NOT_INSTALLED',
          'The speaker similarity model is not installed. Install it in Settings, under Analyzer.'
        );
      }
      const lease = (packageLease = await this.fromPackage(() =>
        this.dependencies.packages.acquire(SPEAKER_PACKAGE_ID)
      ));
      await this.fromPackage(() => this.validatePackage(lease.manifest));
      runtimeLease = await this.dependencies.runtime.reserveLive(controller.signal);
      controller.signal.throwIfAborted();
      const fileBytes = await file.arrayBuffer();
      controller.signal.throwIfAborted();
      const features = await this.request<{ kind: string; frames: number; features: Float32Array }>(
        runtimeLease.worker,
        {
          kind: 'speaker-features',
          id: crypto.randomUUID(),
          manifestUrl: this.dependencies.manifestUrl,
          expectedApplicationSha256: this.dependencies.expectedApplicationSha256,
          file: fileBytes,
          name: file.name,
        },
        [fileBytes],
        controller.signal
      );
      // The acoustic heap is freed while its scheduler lease still blocks queued analysis.
      runtimeLease.worker.terminate();
      const { model, wasm, module } = await this.fromPackage(async () => ({
        model: await readPackageFile(lease, SPEAKER_MODEL_FILE),
        wasm: await lease.readAsset(SPEAKER_WASM_FILE),
        module: await lease.readAsset(SPEAKER_MODULE_FILE),
      }));
      controller.signal.throwIfAborted();
      worker =
        this.dependencies.createWorker?.() ??
        new Worker(new URL('./speaker.worker.ts', import.meta.url), { type: 'module' });
      const result = await this.request<{ type: string; embedding: SpeakerEmbedding }>(
        worker,
        { model, wasm, module, frames: features.frames, features: features.features },
        [
          model.buffer as ArrayBuffer,
          wasm.buffer as ArrayBuffer,
          module.buffer as ArrayBuffer,
          features.features.buffer as ArrayBuffer,
        ],
        controller.signal
      );
      if (!compatibleSpeakerEmbedding(result.embedding))
        throw new ApplicationError(
          'EMBEDDING_UNUSABLE',
          'Speaker worker returned an invalid embedding.'
        );
      this.failure = undefined;
      return result.embedding;
    } catch (error) {
      controller.signal.throwIfAborted();
      throw error;
    } finally {
      worker?.terminate();
      runtimeLease?.release();
      packageLease?.release();
      this.active.delete(controller);
      finished();
      signal?.removeEventListener('abort', abort);
    }
  }

  async compare(
    reference: SpeakerEmbedding,
    embeddings: SpeakerEmbedding[],
    signal?: AbortSignal
  ): Promise<number[]> {
    const referenceVector = asPipelineEmbedding(reference)[0];
    const vectors = embeddings.map((value) => asPipelineEmbedding(value)[0]);
    if (!vectors.length) return [];
    signal?.throwIfAborted();
    const lease = await this.dependencies.runtime.reserveLive(signal);
    try {
      const result = await this.request<{ scores: number[] }>(
        lease.worker,
        {
          kind: 'speaker-compare',
          id: crypto.randomUUID(),
          manifestUrl: this.dependencies.manifestUrl,
          expectedApplicationSha256: this.dependencies.expectedApplicationSha256,
          reference: referenceVector,
          embeddings: vectors,
        },
        [],
        signal ?? new AbortController().signal
      );
      if (
        result.scores.length !== embeddings.length ||
        !result.scores.every((value) => Number.isFinite(value) && Math.abs(value) <= 1)
      ) {
        throw new ApplicationError('EMBEDDING_UNUSABLE', 'Invalid speaker similarity response.');
      }
      return result.scores;
    } finally {
      lease.release();
    }
  }

  async remove(): Promise<void> {
    this.cancel();
    await Promise.all(this.active.values());
    await this.dependencies.packages.remove(SPEAKER_PACKAGE_ID);
    this.failure = undefined;
  }

  cancel(): void {
    for (const controller of this.active.keys()) controller.abort(APP_CANCELED);
  }

  /**
   * Records a failure to open, validate or read the installed package, which repeats on every
   * inference until the package is replaced. Other failures (a busy scheduler, unusable audio)
   * affect only the current inference and leave the capability available.
   */
  private async fromPackage<T>(step: () => T | Promise<T>): Promise<T> {
    try {
      return await step();
    } catch (error) {
      this.failure = error instanceof Error ? error.message : String(error);
      throw error;
    }
  }

  private validatePackage(value: unknown): void {
    const manifest = value as {
      package_id?: string;
      version?: string;
      versions?: Record<string, string>;
      assets?: { path: string; sha256: string }[];
      files?: { path: string; sha256: string }[];
    };
    if (
      !manifest ||
      `${manifest.package_id}@${manifest.version}` !== SPEAKER_PACKAGE_ID ||
      manifest.versions?.preprocessing !== SPEAKER_IDENTITY.preprocessing_id ||
      manifest.versions?.['onnxruntime-web'] !== SPEAKER_RUNTIME_VERSION ||
      ![...(manifest.assets ?? []), ...(manifest.files ?? [])].some(
        (asset) =>
          asset.path === SPEAKER_MODEL_FILE && asset.sha256 === SPEAKER_IDENTITY.artifact_sha256
      ) ||
      !Object.entries(SPEAKER_RUNTIME_HASHES).every(([path, sha256]) =>
        manifest.assets?.some((asset) => asset.path === path && asset.sha256 === sha256)
      )
    ) {
      throw new ApplicationError(
        'EMBEDDING_MODEL_MISMATCH',
        'Installed speaker package does not match the pinned artifact and preprocessing recipe.'
      );
    }
  }

  private request<T>(
    worker: WorkerPort,
    message: unknown,
    transfer: Transferable[],
    signal: AbortSignal
  ): Promise<T> {
    return new Promise((resolve, reject) => {
      const cleanup = () => {
        signal.removeEventListener('abort', abort);
        worker.onmessage = worker.onerror = worker.onmessageerror = null;
      };
      const abort = () => {
        worker.terminate();
        cleanup();
        const reason: unknown = signal.reason;
        reject(reason);
      };
      worker.onmessage = ({ data }) => {
        const event = data as { type?: string; kind?: string; message?: string };
        if (event.type === 'failed' || event.kind === 'speaker-features-error') {
          cleanup();
          reject(
            new ApplicationError(
              'SPEAKER_INFERENCE_FAILED',
              event.message ?? 'Speaker inference failed.'
            )
          );
        } else if (
          event.type === 'complete' ||
          event.kind === 'speaker-features' ||
          event.kind === 'speaker-comparison'
        ) {
          cleanup();
          resolve(data as T);
        }
      };
      worker.onerror = (event) => {
        cleanup();
        reject(new ApplicationError('SPEAKER_INFERENCE_FAILED', event.message));
      };
      worker.onmessageerror = () => {
        cleanup();
        reject(
          new ApplicationError('SPEAKER_INFERENCE_FAILED', 'Invalid speaker worker response.')
        );
      };
      signal.addEventListener('abort', abort, { once: true });
      if (signal.aborted) abort();
      else worker.postMessage(message, transfer);
    });
  }
}
