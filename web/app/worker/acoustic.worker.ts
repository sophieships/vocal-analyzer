import { ApplicationError, validate } from '../application/contracts';
import { parseWorkerRequest } from '../application/worker-protocol';
import type { WorkerEvent, WorkerRequest } from '../application/worker-protocol';
import { getRuntime, installSynthesis, loadedApplicationSha256 } from './runtime';
import { mappedError } from './errors';
import { handleLiveRequest } from './live-worker';
import { handleSpeakerFeatures } from './speaker-feature-worker';
import type { SpeakerFeatureRequest } from './speaker-feature-worker';

const scope = globalThis as unknown as {
  onmessage: (event: MessageEvent<unknown>) => void;
  postMessage(message: unknown): void;
};
let busy = false;
let active: WorkerRequest | undefined;
let cancelled = false;

scope.onmessage = ({ data }) => { void handle(data); };

async function handle(data: unknown): Promise<void> {
  if (data && typeof data === 'object' && 'kind' in data && data.kind === 'live') {
    await handleLiveRequest(data, message => scope.postMessage(message));
    return;
  }
  if (data && typeof data === 'object' && 'kind' in data &&
      (data.kind === 'speaker-features' || data.kind === 'speaker-compare')) {
    await handleSpeakerFeatures(data as SpeakerFeatureRequest);
    return;
  }
  let request: WorkerRequest | undefined;
  let terminal: WorkerEvent | undefined;
  try {
    if (!data || typeof data !== 'object' || !('request' in data)) throw new ApplicationError('CONTRACT_INVALID', 'Missing worker request.');
    request = parseWorkerRequest(data.request);
    const envelope = data as Record<string, unknown>;
    const identity = { version: request.version, requestId: request.requestId, jobId: request.jobId, generation: request.generation };
    const emit = (event: WorkerEvent) => scope.postMessage(event);
    if (request.type === 'cancel') {
      if (active?.requestId === request.requestId && active?.generation === request.generation) cancelled = true;
      return;
    }
    if (request.type === 'release') return;
    if (busy) throw new ApplicationError('JOB_CONFLICT', 'The acoustic worker is busy.');
    if ((request.type === 'analyze' && (!(envelope.bytes instanceof ArrayBuffer) || envelope.bytes.byteLength !== request.audio.byteLength ||
        request.audio.kind !== 'audio')) || typeof envelope.manifestUrl !== 'string' ||
        (envelope.expectedApplicationSha256 != null && typeof envelope.expectedApplicationSha256 !== 'string')) {
      throw new ApplicationError('CONTRACT_INVALID', 'Invalid audio transfer envelope.');
    }
    busy = true;
    active = request;
    cancelled = false;
    let stage = 0;
    const notifyProgress = (message: string, phase: string, fraction: number) => emit({ ...identity, type: 'progress', progress: {
      filename: request?.type === 'analyze' ? request.filename : null, phase, fraction, message,
    } });
    const progress = (message: string) => notifyProgress(message, 'analyzing', Math.min(0.95, 0.25 + stage++ * 0.25));
    const py = await getRuntime(new URL(envelope.manifestUrl, import.meta.url).href, envelope.expectedApplicationSha256 as string | undefined,
      message => notifyProgress(message, 'loading', 0));
    emit({ ...identity, type: 'ready', capabilities: ['analysis', 'wav', 'mp3', 'aiff'] });
    if (request.type === 'synthesize') {
      try {
        await installSynthesis(py);
        py.globals.set('_browser_input', JSON.stringify({ sketch: request.sketch, report: request.report, config: request.config, preferences: request.preferences }));
        const encoded = await py.runPythonAsync('from browser_entry import synthesize_json\nsynthesize_json(_browser_input)');
        if (typeof encoded !== 'string') throw new ApplicationError('CONTRACT_INVALID', 'Python sketch must be JSON.');
        const outcome: unknown = JSON.parse(encoded);
        if (outcome && typeof outcome === 'object' && 'error' in outcome) {
          const error = validate('OperationError', outcome.error);
          throw new ApplicationError(error.code, error.message);
        }
        terminal = { ...identity, type: 'synthesis-result', result: validate('SketchView', outcome), heapBytes: py._module.HEAP8.length };
      } finally {
        py.globals.delete('_browser_input');
        await py.runPythonAsync('import gc; gc.collect(); None');
      }
      return;
    }
    if (request.type === 'present' || request.type === 'exercises') {
      try {
        const input = request.type === 'present'
          ? { report: request.report, config: request.config, preferences: request.preferences, basis: request.basis }
          : { reports: request.reports, config: request.config, preferences: request.preferences };
        const operation = request.type === 'present' ? 'present_json' : 'exercises_json';
        py.globals.set('_browser_input', JSON.stringify(input));
        const encoded = await py.runPythonAsync(`from browser_entry import ${operation}\n${operation}(_browser_input)`);
        if (typeof encoded !== 'string') throw new ApplicationError('CONTRACT_INVALID', 'Python report must be JSON.');
        const result = JSON.parse(encoded);
        terminal = request.type === 'present'
          ? { ...identity, type: 'result', result: validate('AnalysisReport', result.report), artifacts: [], heapBytes: py._module.HEAP8.length }
          : { ...identity, type: 'exercises-result', result: validate('ExerciseLibrary', result), heapBytes: py._module.HEAP8.length };
      } finally {
        py.globals.delete('_browser_input');
        await py.runPythonAsync('import gc; gc.collect(); None');
      }
      return;
    }
    const filename = request.filename.replaceAll('\\', '/').split('/').pop()!;
    const path = `/tmp/${crypto.randomUUID()}-${filename}`;
    let written = false;
    try {
      py.FS.writeFile(path, new Uint8Array(envelope.bytes as ArrayBuffer));
      written = true;
      envelope.bytes = undefined;
      py.globals.set('_browser_input', JSON.stringify({ path, settings: request.settings, config: request.config, preferences: request.preferences,
        speakerEmbedding: request.speakerEmbedding, referenceEmbedding: request.referenceEmbedding,
        speakerUnavailableReason: request.speakerUnavailableReason,
        provenance: { ...request.provenance, runtime: { ...request.provenance.runtime, application_sha256: loadedApplicationSha256() } } }));
      py.globals.set('_browser_progress', progress);
      py.globals.set('_browser_cancelled', () => cancelled);
      const encoded = await py.runPythonAsync(`
from browser_entry import analyze_json
analyze_json(_browser_input, _browser_progress, _browser_cancelled)
`);
      if (typeof encoded !== 'string') throw new ApplicationError('CONTRACT_INVALID', 'Python report must be JSON.');
      const outcome: unknown = JSON.parse(encoded);
      if (!outcome || typeof outcome !== 'object') throw new ApplicationError('CONTRACT_INVALID', 'Invalid Python outcome.');
      if ('error' in outcome) {
        const error = validate('OperationError', outcome.error);
        throw new ApplicationError(error.code, error.message);
      }
      if (!('report' in outcome)) throw new ApplicationError('CONTRACT_INVALID', 'Missing Python report.');
      const report = { ...(outcome.report as object), runtime_sha256: loadedApplicationSha256() };
      terminal = { ...identity, type: 'result', result: validate('AnalysisReport', report), artifacts: [], heapBytes: py._module.HEAP8.length };
    } finally {
      py.globals.delete('_browser_input');
      py.globals.delete('_browser_progress');
      py.globals.delete('_browser_cancelled');
      if (written) py.FS.unlink(path);
      await py.runPythonAsync('import gc; gc.collect(); None');
    }
  } catch (error) {
    if (request) terminal = { version: request.version, requestId: request.requestId, jobId: request.jobId, generation: request.generation, type: 'error', error: mappedError(error) };
  } finally {
    if (request === active) { active = undefined; busy = false; }
    if (terminal) scope.postMessage(terminal);
  }
}
