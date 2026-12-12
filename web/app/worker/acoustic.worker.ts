import { ApplicationError, validate } from '../application/contracts';
import { parseWorkerRequest } from '../application/worker-protocol';
import type { WorkerEvent, WorkerRequest } from '../application/worker-protocol';
import { getRuntime, loadedApplicationSha256 } from './runtime';
import { applyTranscriptEdit } from './transcript-edit';
import { decodeAudio, type AudioInput } from '../application/audio-decode';
import { mappedError } from './errors';
import { discardLiveCore, liveCore } from './live-core';
import { handleLiveRequest } from './live-worker';
import { handleSpeakerFeatures } from './speaker-feature-worker';
import type { SpeakerFeatureRequest } from './speaker-feature-worker';

// eslint-disable-next-line no-restricted-syntax -- dedicated worker global scope boundary
const scope = globalThis as unknown as {
  onmessage: (event: MessageEvent<unknown>) => void;
  postMessage(message: unknown): void;
};
let busy = false;
let active: WorkerRequest | undefined;
let cancelled = false;

scope.onmessage = ({ data }) => {
  void handle(data);
};

async function handle(data: unknown): Promise<void> {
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
    if (
      (request.type === 'analyze' && request.audio.kind !== 'audio') ||
      typeof envelope.manifestUrl !== 'string' ||
      (envelope.expectedApplicationSha256 != null &&
        typeof envelope.expectedApplicationSha256 !== 'string')
    ) {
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
    let pcm: Awaited<ReturnType<typeof decodeAudio>> | undefined;
    if (request.type === 'analyze') {
      notifyProgress('Decoding source recording', 'loading', 0);
      pcm = await decodeAudio(
        envelope.audio as AudioInput,
        request.filename,
        request.audio.byteLength ?? -1,
        liveCore,
        discardLiveCore
      );
      envelope.audio = undefined;
    }
    const py = await getRuntime(
      new URL(envelope.manifestUrl, import.meta.url).href,
      envelope.expectedApplicationSha256 as string | undefined,
      (message) => notifyProgress(message, 'loading', 0)
    );
    const core = await liveCore();
    py.globals.set('_goal_profile_json', core.goalProfileJson);
    if (request.type === 'exercises')
      py.globals.set('_exercise_target_profile_json', core.exerciseTargetProfileJson);
    emit({ ...identity, type: 'ready', capabilities: ['analysis', 'wav', 'mp3', 'aiff'] });
    if (request.type === 'present' || request.type === 'exercises') {
      try {
        const input = {
          config: request.config,
          preferences: request.preferences,
          ...(request.type === 'present'
            ? { report: request.report }
            : { reports: request.reports }),
        };
        const operation = {
          present: 'present_json',
          exercises: 'exercises_json',
        }[request.type];
        py.globals.set('_browser_input', JSON.stringify(input));
        const encoded = await py.runPythonAsync(
          `from browser_entry import ${operation}\n${operation}(_browser_input)`
        );
        if (typeof encoded !== 'string')
          throw new ApplicationError('CONTRACT_INVALID', 'Python report must be JSON.');
        const result = JSON.parse(encoded) as Record<string, unknown>;
        const heapBytes = py._module.HEAP8.length;
        if (request.type === 'present')
          terminal = {
            ...identity,
            type: 'result',
            result: validate('AnalysisReport', result.report),
            artifacts: [],
            heapBytes,
          };
        else
          terminal = {
            ...identity,
            type: 'exercises-result',
            result: validate('ExerciseLibrary', result),
            heapBytes,
          };
      } finally {
        py.globals.delete('_browser_input');
        py.globals.delete('_goal_profile_json');
        if (request.type === 'exercises') py.globals.delete('_exercise_target_profile_json');
        await py.runPythonAsync('import gc; gc.collect(); None');
      }
      return;
    }
    try {
      if (!pcm) throw new ApplicationError('CONTRACT_INVALID', 'Missing audio samples.');
      py.globals.set('_browser_pcm', pcm.samples);
      py.globals.set('_browser_rate', pcm.sampleRate);
      pcm = undefined;
      py.globals.set(
        '_browser_input',
        JSON.stringify({
          settings: request.settings,
          config: request.config,
          preferences: request.preferences,
          speakerEmbedding: request.speakerEmbedding,
          referenceEmbedding: request.referenceEmbedding,
          speakerUnavailableReason: request.speakerUnavailableReason,
          editedTranscript: request.editedTranscript,
          provenance: {
            ...request.provenance,
            runtime: {
              ...request.provenance.runtime,
              application_sha256: loadedApplicationSha256(),
            },
          },
        })
      );
      py.globals.set('_browser_progress', progress);
      py.globals.set('_browser_cancelled', () => cancelled);
      const encoded = await py.runPythonAsync(`
from browser_entry import analyze_json
analyze_json(_browser_input, _browser_pcm.to_py(), _browser_rate, _browser_progress, _browser_cancelled)
`);
      if (typeof encoded !== 'string')
        throw new ApplicationError('CONTRACT_INVALID', 'Python report must be JSON.');
      const outcome: unknown = JSON.parse(encoded);
      if (!outcome || typeof outcome !== 'object')
        throw new ApplicationError('CONTRACT_INVALID', 'Invalid Python outcome.');
      if ('error' in outcome) {
        const error = validate('OperationError', outcome.error);
        throw new ApplicationError(error.code, error.message);
      }
      if (!('report' in outcome))
        throw new ApplicationError('CONTRACT_INVALID', 'Missing Python report.');
      const report = { ...(outcome.report as object), runtime_sha256: loadedApplicationSha256() };
      terminal = {
        ...identity,
        type: 'result',
        result: validate('AnalysisReport', report),
        artifacts: [],
        heapBytes: py._module.HEAP8.length,
      };
    } finally {
      py.globals.delete('_browser_input');
      py.globals.delete('_goal_profile_json');
      py.globals.delete('_browser_progress');
      py.globals.delete('_browser_cancelled');
      py.globals.delete('_browser_pcm');
      py.globals.delete('_browser_rate');
      await py.runPythonAsync('import gc; gc.collect(); None');
    }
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
