import type { AnalysisReport } from '../application/contracts';
import { reportTransport } from './report-transport';
import { ApplicationError, validate } from '../application/contracts';
import { parseWorkerRequest } from '../application/worker-protocol';
import type { WorkerEvent, WorkerRequest } from '../application/worker-protocol';
import { savedAnalysis } from './saved-analysis';
import { applyTranscriptEdit } from './transcript-edit';
import { decodeAudio, type AudioInput } from '../application/audio-decode';
import { mappedError } from './errors';
import { liveCore, newCore } from './live-core';
import { attachVowelSnapshot } from './vowel-snapshot';
import { handleLiveRequest } from './live-worker';
import { handleSpeakerFeatures } from './speaker-feature-worker';
import type { SpeakerFeatureRequest } from './speaker-feature-worker';

// eslint-disable-next-line no-restricted-syntax -- dedicated worker global scope boundary
const scope = globalThis as unknown as {
  onmessage: (event: MessageEvent<unknown>) => void;
  postMessage(message: unknown, transfer?: Transferable[]): void;
};
let busy = false;
let active: WorkerRequest | undefined;
let cancelled = false;

scope.onmessage = ({ data }) => {
  void handle(data);
};

async function handle(data: unknown): Promise<void> {
  if (data && typeof data === 'object' && 'kind' in data && data.kind === 'vowel-snapshot') {
    if ('port' in data && data.port instanceof MessagePort)
      await attachVowelSnapshot(data.port, liveCore());
    return;
  }
  if (data && typeof data === 'object' && 'kind' in data && data.kind === 'live') {
    await handleLiveRequest(data, (message) => scope.postMessage(message));
    return;
  }
  if (data && typeof data === 'object' && 'kind' in data && data.kind === 'speaker-features') {
    await handleSpeakerFeatures(data as SpeakerFeatureRequest);
    return;
  }
  let request: WorkerRequest | undefined;
  let terminal: WorkerEvent | undefined;
  try {
    if (!data || typeof data !== 'object' || !('request' in data))
      throw new ApplicationError('CONTRACT_INVALID', 'Missing worker request.');
    request = parseWorkerRequest(data.request);
    const envelope = data as Record<string, unknown>;
    const identity = {
      version: request.version,
      requestId: request.requestId,
      jobId: request.jobId,
      generation: request.generation,
    };
    const emit = (event: WorkerEvent) => scope.postMessage(event);
    if (request.type === 'cancel') {
      if (active?.requestId === request.requestId && active?.generation === request.generation)
        cancelled = true;
      return;
    }
    if (request.type === 'release') return;
    if (busy) throw new ApplicationError('JOB_CONFLICT', 'The analyzer is busy.');
    if (request.type === 'edit-transcript') {
      terminal = {
        ...identity,
        type: 'edit-transcript-result',
        result: validate('EditedTranscript', applyTranscriptEdit(request)),
        heapBytes: 0,
      };
      return;
    }
    if (request.audio.kind !== 'audio') {
      throw new ApplicationError('CONTRACT_INVALID', 'Invalid audio transfer envelope.');
    }
    busy = true;
    active = request;
    cancelled = false;
    let stage = 0;
    const notifyProgress = (message: string, phase: string, fraction: number) =>
      emit({
        ...identity,
        type: 'progress',
        progress: {
          filename: request?.type === 'analyze' ? request.filename : null,
          phase,
          fraction,
          message,
        },
      });
    const progress = (message: string) =>
      notifyProgress(message, 'analyzing', Math.min(0.95, 0.25 + stage++ * 0.25));
    notifyProgress('Decoding source recording', 'loading', 0);
    const pcm = await decodeAudio(
      envelope.audio as AudioInput,
      request.filename,
      request.audio.byteLength ?? -1,
      newCore
    );
    envelope.audio = undefined;
    emit({ ...identity, type: 'ready', capabilities: ['analysis', 'wav', 'mp3', 'aiff'] });
    const persist = (blob: Blob) =>
      new Promise<void>((resolve) => {
        const { port1, port2 } = new MessageChannel();
        port1.onmessage = () => {
          port1.close();
          resolve();
        };
        scope.postMessage(blob, [port2]);
      });
    const { report, heapBytes } = await savedAnalysis(
      request,
      pcm,
      newCore,
      progress,
      envelope.checkpoint as Blob | undefined,
      envelope.persist ? persist : undefined
    );
    if (cancelled) throw new ApplicationError('CANCELLED', 'Analysis canceled.');
    terminal = {
      ...identity,
      type: 'result',
      ...reportTransport(
        request.jobId,
        report,
        envelope.previousReading as AnalysisReport['reading_vowels']
      ),
      heapBytes: Math.max(pcm.decoderHeap ?? 0, heapBytes),
    };
  } catch (error) {
    if (request)
      terminal = {
        version: request.version,
        requestId: request.requestId,
        jobId: request.jobId,
        generation: request.generation,
        type: 'error',
        error: mappedError(error),
      };
  } finally {
    if (request === active) {
      active = undefined;
      busy = false;
    }
    if (terminal) scope.postMessage(terminal);
  }
}
