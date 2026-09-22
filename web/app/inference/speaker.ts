import { ApplicationError } from '../application/contracts';
import { compatibleSpeakerEmbedding, SPEAKER_IDENTITY, SPEAKER_MODEL_FILE, SPEAKER_MODULE_FILE, SPEAKER_PACKAGE_ID, SPEAKER_WASM_FILE } from './speaker-identity';
import type { SpeakerEmbedding } from './speaker-identity';

interface WorkerPort {
  postMessage(message: unknown, transfer?: Transferable[]): void;
  terminate(): void;
  onmessage: ((event: MessageEvent<unknown>) => void) | null;
  onerror: ((event: ErrorEvent) => void) | null;
  onmessageerror: ((event: MessageEvent<unknown>) => void) | null;
}
interface PackageLease {
  manifest: unknown;
  readAsset(path: string): Promise<Uint8Array>;
  release(): void;
}
export interface SpeakerDependencies {
  packages: {
    acquire(id: string): Promise<PackageLease>;
    remove(id: string): Promise<void>;
  };
  runtime: { reserveLive(): Promise<{ worker: WorkerPort; release(): void }> };
  manifestUrl: string;
  expectedApplicationSha256?: string;
  createWorker?: () => WorkerPort;
}
export type SpeakerCapability = {
  state: 'uninstalled' | 'incompatible' | 'unsupported' | 'failed' | 'available';
  reason?: string;
};
const abortError = () => new DOMException('Speaker inference cancelled.', 'AbortError');
export class BrowserSpeakerInference {
  private active = new Set<AbortController>();
  private failure?: string;
  constructor(private readonly dependencies: SpeakerDependencies) {}

  async capability(): Promise<SpeakerCapability> {
    if (typeof WebAssembly !== 'object' || typeof Worker === 'undefined') return { state: 'unsupported' };
    let lease: PackageLease;
    try { lease = await this.dependencies.packages.acquire(SPEAKER_PACKAGE_ID); }
    catch { return { state: 'uninstalled' }; }
    try {
      this.validatePackage(lease.manifest);
      return this.failure ? { state: 'failed', reason: this.failure } : { state: 'available' };
    } catch (error) {
      return { state: 'incompatible', reason: String(error) };
    } finally { lease.release(); }
  }

  async infer(file: File, signal?: AbortSignal): Promise<SpeakerEmbedding> {
    signal?.throwIfAborted();
    const controller = new AbortController();
    const abort = () => controller.abort();
    signal?.addEventListener('abort', abort, { once: true });
    this.active.add(controller);
    let packageLease: PackageLease | undefined;
    let runtimeLease: Awaited<ReturnType<SpeakerDependencies['runtime']['reserveLive']>> | undefined;
    let worker: WorkerPort | undefined;
    try {
      packageLease = await this.dependencies.packages.acquire(SPEAKER_PACKAGE_ID);
      this.validatePackage(packageLease.manifest);
      runtimeLease = await this.dependencies.runtime.reserveLive();
      controller.signal.throwIfAborted();
      const fileBytes = await file.arrayBuffer();
      controller.signal.throwIfAborted();
      const features = await this.request<{ kind: string; frames: number; features: Float32Array }>(
        runtimeLease.worker,
        { kind: 'speaker-features', id: crypto.randomUUID(), manifestUrl: this.dependencies.manifestUrl,
          expectedApplicationSha256: this.dependencies.expectedApplicationSha256, file: fileBytes, name: file.name },
        [fileBytes], controller.signal,
      );
      // The acoustic heap is freed while its scheduler lease still blocks queued analysis.
      runtimeLease.worker.terminate();
      const model = await packageLease.readAsset(SPEAKER_MODEL_FILE);
      const wasm = await packageLease.readAsset(SPEAKER_WASM_FILE);
      const module = await packageLease.readAsset(SPEAKER_MODULE_FILE);
      controller.signal.throwIfAborted();
      worker = this.dependencies.createWorker?.() ?? new Worker(new URL('./speaker.worker.ts', import.meta.url), { type: 'module' });
      const result = await this.request<{ type: string; embedding: SpeakerEmbedding }>(worker,
        { model, wasm, module, frames: features.frames, features: features.features },
        [model.buffer as ArrayBuffer, wasm.buffer as ArrayBuffer, module.buffer as ArrayBuffer, features.features.buffer as ArrayBuffer], controller.signal);
      if (!compatibleSpeakerEmbedding(result.embedding)) throw new ApplicationError('EMBEDDING_UNUSABLE', 'Speaker worker returned an invalid embedding.');
      this.failure = undefined;
      return result.embedding;
    } catch (error) {
      if (!controller.signal.aborted) this.failure = error instanceof Error ? error.message : String(error);
      throw error;
    } finally {
      worker?.terminate();
      runtimeLease?.release();
      packageLease?.release();
      this.active.delete(controller);
      signal?.removeEventListener('abort', abort);
    }
  }

  async remove(): Promise<void> {
    this.cancel();
    // A removal during an active lease fails in the installer until its owner releases.
    await this.dependencies.packages.remove(SPEAKER_PACKAGE_ID);
    this.failure = undefined;
  }

  cancel(): void { for (const controller of this.active) controller.abort(); }

  private validatePackage(value: unknown): void {
    const manifest = value as { package_id?: string; version?: string; versions?: Record<string, string>; assets?: { path: string; sha256: string }[] };
    if (!manifest || `${manifest.package_id}@${manifest.version}` !== SPEAKER_PACKAGE_ID
      || manifest.versions?.preprocessing !== SPEAKER_IDENTITY.preprocessing_id
      || manifest.versions?.['onnxruntime-web'] !== '1.24.3'
      || !manifest.assets?.some(asset => asset.path === SPEAKER_MODEL_FILE && asset.sha256 === SPEAKER_IDENTITY.artifact_sha256)) {
      throw new ApplicationError('EMBEDDING_MODEL_MISMATCH', 'Installed speaker package does not match the pinned artifact and preprocessing recipe.');
    }
  }

  private request<T>(worker: WorkerPort, message: unknown, transfer: Transferable[], signal: AbortSignal): Promise<T> {
    return new Promise((resolve, reject) => {
      const cleanup = () => {
        signal.removeEventListener('abort', abort);
        worker.onmessage = worker.onerror = worker.onmessageerror = null;
      };
      const abort = () => { worker.terminate(); cleanup(); reject(abortError()); };
      worker.onmessage = ({ data }) => {
        const event = data as { type?: string; kind?: string; message?: string };
        if (event.type === 'failed' || event.kind === 'speaker-features-error') {
          cleanup(); reject(new ApplicationError('SPEAKER_INFERENCE_FAILED', event.message ?? 'Speaker inference failed.'));
        } else if (event.type === 'complete' || event.kind === 'speaker-features') {
          cleanup(); resolve(data as T);
        }
      };
      worker.onerror = event => { cleanup(); reject(new ApplicationError('SPEAKER_INFERENCE_FAILED', event.message)); };
      worker.onmessageerror = () => { cleanup(); reject(new ApplicationError('SPEAKER_INFERENCE_FAILED', 'Invalid speaker worker response.')); };
      signal.addEventListener('abort', abort, { once: true });
      if (signal.aborted) abort();
      else worker.postMessage(message, transfer);
    });
  }
}
