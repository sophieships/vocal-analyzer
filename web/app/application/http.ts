import { createRequestCache } from './request-cache';
import { installed_limits as installedLimits } from './catalog.json';
import { ApplicationError, validate, validateSettings } from './contracts';
import type { ContractName, Contracts, AnalysisSettings } from './contracts';
import type { ApplicationOperations, AudioArtifact } from './operations';
import { authorizedFetch, authErrorMessage, getKey } from '../shared/auth-fetch';
import { combineAbortSignals } from '../shared/cancellation';

interface HttpEnvironment {
  fetch: typeof fetch;
  eventSource(url: string): EventSource;
  webSocket(url: string, protocols: string[]): WebSocket;
  origin: string;
  authKey(): string | null;
  authError(status: number): string | null;
}
type HttpRequestInit = RequestInit & {
  // An audio upload can take longer than 30 seconds on a slow connection.
  deadlineExemption?: 'audio-upload' | 'speaker-similarity' | 're-analysis';
  unshared?: boolean;
};

const segment = (id: string) => {
  if (typeof id !== 'string' || !id.trim())
    throw new ApplicationError('CONTRACT_INVALID', 'A resource ID is required.');
  return encodeURIComponent(id);
};
export function createHttpApplication(
  transports: Partial<HttpEnvironment> = {}
): ApplicationOperations {
  const env: HttpEnvironment = {
    fetch: transports.fetch ?? authorizedFetch((input, init) => window.fetch(input, init), window),
    eventSource: transports.eventSource ?? ((url) => new EventSource(url)),
    webSocket: transports.webSocket ?? ((url, protocols) => new WebSocket(url, protocols)),
    origin: transports.origin ?? window.location.origin,
    authKey: transports.authKey ?? (() => getKey(window)),
    authError: transports.authError ?? authErrorMessage,
  };
  const url = (path: string) => '/api/v1' + path;
  const reads = createRequestCache();
  async function request(
    path: string,
    { deadlineExemption, ...init }: HttpRequestInit = {},
    read?: (response: Response) => Promise<unknown>
  ): Promise<unknown> {
    const deadline = deadlineExemption ? undefined : AbortSignal.timeout(30_000);
    const combined =
      deadline && init.signal ? combineAbortSignals(init.signal, deadline) : undefined;
    const signal = combined?.signal ?? deadline ?? init.signal;
    const mutates = init.method != null && init.method !== 'GET' && init.method !== 'HEAD';
    if (mutates) reads.clear();
    try {
      let response: Response;
      try {
        response = await env.fetch(url(path), { ...init, signal });
      } catch (error) {
        throw new ApplicationError(
          'NETWORK_ERROR',
          error instanceof Error ? error.message : 'Request failed.'
        );
      }
      if (mutates) reads.clear();
      if (response.ok) return read ? await read(response) : response;

      let payload: unknown;
      try {
        payload = await response.json();
      } catch {
        throw new ApplicationError(
          'HTTP_ERROR',
          env.authError(response.status) || response.statusText || 'Request failed.',
          response.status
        );
      }
      const error = validate('OperationError', payload);
      throw new ApplicationError(
        error.code,
        env.authError(response.status) || error.message,
        response.status,
        error.details
      );
    } catch (error) {
      if (deadline?.aborted && signal?.reason === deadline.reason) {
        throw new ApplicationError('TIMEOUT', 'The request timed out. Try again.');
      }
      signal?.throwIfAborted();
      throw error;
    } finally {
      combined?.dispose();
    }
  }
  async function json<K extends ContractName>(
    path: string,
    name: K,
    init?: HttpRequestInit,
    onResponse?: (response: Response) => void
  ): Promise<Contracts[K]> {
    const load = () =>
      request(path, init, async (response) => {
        onResponse?.(response);
        let payload: unknown;
        try {
          payload = await response.json();
        } catch {
          throw new ApplicationError('CONTRACT_INVALID', 'Response was not valid JSON.');
        }
        return validate(name, payload);
      });
    const payload =
      (!init?.method || init.method === 'GET') && !init?.unshared
        ? await reads.read(path, load, path === '/config' ? 5000 : 0)
        : await load();
    return payload as Contracts[K];
  }
  const body = (
    data: unknown,
    method: string,
    headers: Record<string, string> = {}
  ): RequestInit => ({
    method,
    headers: { 'Content-Type': 'application/json', ...headers },
    body: JSON.stringify(data),
  });
  // The ETag of the last preferences this page read or wrote. A patch sends it as If-Match, so
  // the server refuses the patch when another tab or the CLI changed the preferences since.
  // `preferencesWrites` counts successful patches: a read issued before the latest one may
  // answer after it with the older tag, so its tag is not kept.
  let preferencesTag: string | null = null;
  let preferencesWrites = 0;
  function form(settings: AnalysisSettings, file?: File): FormData {
    const data = new FormData();
    for (const [key, value] of Object.entries(validateSettings(settings)))
      if (value != null) data.append(key, String(value));
    if (file) data.append('file', file);
    return data;
  }
  async function audio(path: string, signal?: AbortSignal): Promise<AudioArtifact> {
    try {
      await request(path, { method: 'HEAD', signal });
    } catch (error) {
      if (!(error instanceof ApplicationError) || error.status == null) throw error;
      await request(path, { signal });
    }
    return { url: url(path), release() {} };
  }
  return {
    getTargets: () => json('/targets', 'Targets'),
    getExercises: () => json('/exercises', 'ExerciseLibrary'),
    listPracticeRecords: () => json('/practice-records', 'PracticeRecordList'),
    async createPracticeRecord(record) {
      try {
        return await json(
          '/practice-records',
          'PracticeRecord',
          body(validate('PracticeRecordCreate', record), 'POST')
        );
      } catch (error) {
        // The same code the browser store raises, so callers handle one conflict.
        if (error instanceof ApplicationError && error.code === 'practice_record_conflict')
          throw new ApplicationError(
            'PRACTICE_RECORD_CONFLICT',
            error.message,
            error.status,
            error.details
          );
        throw error;
      }
    },
    async deletePracticeRecord(id) {
      await request('/practice-records/' + segment(id), { method: 'DELETE', keepalive: true });
    },
    listReferences: () => json('/references', 'ReferenceList'),
    createReference(name, file) {
      const data = new FormData();
      data.append('name', name);
      data.append('file', file);
      return json('/references', 'Reference', {
        method: 'POST',
        body: data,
        deadlineExemption: 'audio-upload',
      });
    },
    async deleteReference(name) {
      await request('/references/' + segment(name), { method: 'DELETE' });
    },
    // Recomputing missing speaker vectors can take longer than the deadline.
    similarityTrajectory: (reference = 'earliest') =>
      json(
        '/sessions/similarity-trajectory?reference=' + segment(reference),
        'SimilarityTrajectory',
        { deadlineExemption: 'speaker-similarity' }
      ),
    authStatus: () => json('/auth', 'AuthStatus'),
    checkAuth: () => json('/auth/check', 'AuthCheck', { method: 'POST' }),
    getDocsLinks: () => json('/docs-links', 'DocsLinks'),
    getEvidenceStatus: () => json('/evidence-status', 'EvidenceCatalog'),
    getBenchmarkHistory: (suite) =>
      json(
        '/benchmarks/history?limit=200' + (suite ? '&suite=' + segment(suite) : ''),
        'BenchmarkPayload'
      ),
    getBenchmarkRun: (id) => json('/benchmarks/runs/' + segment(id), 'BenchmarkPayload'),
    getBenchmarkResults: (id) =>
      json('/benchmarks/runs/' + segment(id) + '/results', 'BenchmarkPayload'),
    getBenchmarkPerformance: () => json('/benchmarks/perf/history?limit=50', 'BenchmarkPayload'),
    getBenchmarkTolerances: () => json('/benchmarks/tolerances', 'BenchmarkPayload'),
    compareBenchmarks: (metric, runIds, entryId) =>
      json(
        '/benchmarks/compare?metric=' +
          segment(metric) +
          '&run_ids=' +
          encodeURIComponent(runIds.join(',')) +
          (entryId ? '&entry_id=' + segment(entryId) : ''),
        'BenchmarkPayload'
      ),
    getConfig: () => json('/config', 'AppConfig', { cache: 'no-store' }),
    updateConfig: (update) =>
      json('/config', 'AppConfig', body(validate('ConfigUpdate', update), 'PUT')),
    getCapabilities: async () => ({
      environment: 'http',
      analysis: true,
      live: true,
      cancel: false,
      analysisMaxSeconds: installedLimits.analysis_max_seconds,
      liveMaxSeconds: installedLimits.live_max_seconds,
      optional: (await json('/config', 'AppConfig')).capabilities,
    }),
    getProfiles: () => json('/profiles', 'Profiles'),
    getPreferences() {
      const writesAtRequest = preferencesWrites;
      return json('/preferences', 'Preferences', undefined, (response) => {
        if (preferencesWrites === writesAtRequest) preferencesTag = response.headers.get('ETag');
      });
    },
    async patchPreferences(patch) {
      const precondition: Record<string, string> = preferencesTag
        ? { 'If-Match': preferencesTag }
        : {};
      try {
        return await json(
          '/preferences',
          'Preferences',
          body(validate('PreferencesPatch', patch), 'PATCH', precondition),
          (response) => {
            preferencesWrites += 1;
            preferencesTag = response.headers.get('ETag');
          }
        );
      } catch (error) {
        // The same code the browser store raises, so callers handle one conflict.
        if (error instanceof ApplicationError && error.code === 'preferences_conflict')
          throw new ApplicationError(
            'PREFERENCES_CONFLICT',
            error.message,
            error.status,
            error.details
          );
        throw error;
      }
    },
    listSessions: (cursor, unshared) =>
      json('/sessions?limit=50' + (cursor ? '&cursor=' + segment(cursor) : ''), 'SessionList', {
        unshared,
      }),
    getSession: (id) => json('/sessions/' + segment(id), 'Session'),
    async deleteSession(id) {
      try {
        // keepalive: a delete flushed as the page is hidden or closed must still reach the server.
        await request('/sessions/' + segment(id), { method: 'DELETE', keepalive: true });
      } catch (error) {
        if (!(error instanceof ApplicationError && error.status === 404)) throw error;
      }
    },
    sessionAudio: (id, signal) => audio('/sessions/' + segment(id) + '/audio', signal),
    jobAudio: (id) =>
      new Promise((resolve) =>
        resolve({ url: url('/jobs/' + segment(id) + '/audio'), release() {} })
      ),
    finalizeRecording(file, settings, mode, label, recordId) {
      const body = form(settings, file);
      body.set('mode', mode);
      if (label) body.set('label', label);
      if (recordId) body.set('record_id', recordId);
      return json('/jobs', 'JobAccepted', {
        method: 'POST',
        body,
        deadlineExemption: 'audio-upload',
      });
    },
    startAnalysis: (file, settings) =>
      json('/jobs', 'JobAccepted', {
        method: 'POST',
        body: form(settings, file),
        deadlineExemption: 'audio-upload',
      }),
    rerunSession(id, settings, transcriptSource) {
      const data = form(settings);
      // Whisper's words are the server's default, so only an edited source is sent.
      if (transcriptSource === 'edited') data.set('transcript_source', transcriptSource);
      // The server copies the stored recording before acknowledging the job.
      return json('/sessions/' + segment(id) + '/jobs', 'JobAccepted', {
        method: 'POST',
        body: data,
        deadlineExemption: 're-analysis',
      });
    },
    putSessionTranscript: (id, words) =>
      json('/sessions/' + segment(id) + '/transcript', 'EditedTranscript', body({ words }, 'PUT')),
    submitHeldJob: (id) =>
      json('/jobs/' + segment(id) + '/analyze', 'JobAccepted', { method: 'POST' }),
    getJob: (id) => json('/jobs/' + segment(id), 'Job'),
    listActiveJobs: (unshared) => json('/jobs?status=active', 'ActiveJobList', { unshared }),
    async hasAnalysis(id) {
      try {
        await json('/jobs/' + segment(id), 'Job');
        return true;
      } catch (error) {
        if (error instanceof ApplicationError && error.status === 404) return false;
        throw error;
      }
    },
    cancelJob: (id) =>
      new Promise((_resolve, reject) => {
        segment(id);
        reject(
          new ApplicationError(
            'CAPABILITY_UNSUPPORTED',
            'This server does not support canceling active analyses.'
          )
        );
      }),
    watchJob(id, onEvent, options = {}) {
      const maxReconnects = options.maxReconnects ?? 10;
      if (!Number.isInteger(maxReconnects) || maxReconnects < 0)
        throw new ApplicationError('CONTRACT_INVALID', 'Invalid reconnect limit.');
      // A job event stream can stay open for the duration of the analysis.
      const source = env.eventSource(url('/jobs/' + segment(id) + '/events'));
      let reconnects = 0;
      function fail(error: unknown) {
        source.close();
        onEvent({
          type: 'error',
          error: {
            code: error instanceof ApplicationError ? error.code : 'CONTRACT_INVALID',
            message: error instanceof Error ? error.message : 'Invalid job event.',
          },
        });
      }
      function frame(event: MessageEvent<string>) {
        let payload: unknown;
        try {
          payload = JSON.parse(event.data);
        } catch {
          return;
        }
        try {
          onEvent({ type: 'progress', progress: validate('JobProgress', payload) });
        } catch (error) {
          fail(error);
        }
      }
      source.addEventListener('snapshot', frame as EventListener);
      source.addEventListener('progress', frame as EventListener);
      source.addEventListener('done', (event: MessageEvent<string>) => {
        try {
          const accepted = validate('JobAccepted', JSON.parse(event.data));
          if (accepted.job_id !== id)
            throw new ApplicationError('CONTRACT_INVALID', 'Job event ID does not match.');
          source.close();
          onEvent({ type: 'done', jobId: id });
        } catch (error) {
          fail(error);
        }
      });
      source.addEventListener('error', (event) => {
        const data = (event as MessageEvent<string>).data;
        if (!data) {
          reconnects += 1;
          if (reconnects > maxReconnects)
            fail(
              new ApplicationError(
                'CONNECTION_LOST',
                'Lost connection to the analyzer. Reload the page to see the result.'
              )
            );
          else onEvent({ type: 'reconnecting', attempt: reconnects });
          return;
        }
        try {
          const error = validate('OperationError', JSON.parse(data));
          source.close();
          onEvent({ type: 'error', error });
        } catch (error) {
          fail(error);
        }
      });
      return { close: () => source.close() };
    },
    startLive(config, onEvent, finalize, settings = {}) {
      validateSettings(settings);
      validate('RealtimeStart', config);
      const endpoint = new URL(url('/realtime/ws'), env.origin);
      endpoint.protocol = endpoint.protocol === 'https:' ? 'wss:' : 'ws:';
      const key = env.authKey();
      const encoded = key
        ? btoa(
            Array.from(new TextEncoder().encode(key), (byte) => String.fromCharCode(byte)).join('')
          )
            .replace(/\+/g, '-')
            .replace(/\//g, '_')
            .replace(/=+$/, '')
        : '';
      // The WebSocket stays open for the duration of the live take, beyond the HTTP deadline.
      const socket = env.webSocket(
        endpoint.href,
        key ? ['vocal-realtime', 'vocal-auth.' + encoded] : []
      );
      socket.binaryType = 'arraybuffer';
      function close() {
        socket.onopen = null;
        socket.onmessage = null;
        socket.onerror = null;
        socket.onclose = null;
        socket.close();
      }
      function fail(error: unknown) {
        close();
        onEvent({
          type: 'error',
          error: {
            code: error instanceof ApplicationError ? error.code : 'CONTRACT_INVALID',
            message: error instanceof Error ? error.message : 'Invalid realtime event.',
          },
        });
      }
      function send(data: string | ArrayBuffer) {
        if (socket.readyState !== 1)
          throw new ApplicationError('CONNECTION_LOST', 'Realtime connection is not open.');
        socket.send(data);
      }
      socket.onopen = () => {
        try {
          send(
            JSON.stringify({
              type: 'start',
              config,
              ...settings,
              ...(finalize ? { finalize } : {}),
            })
          );
        } catch {
          fail(
            new ApplicationError(
              'NETWORK_ERROR',
              'Realtime start failed before the session was ready.'
            )
          );
        }
      };
      socket.onmessage = (event: MessageEvent<string>) => {
        try {
          const message = JSON.parse(event.data) as Record<string, unknown>;
          switch (message.type) {
            case 'started':
              onEvent({ type: 'started', config: validate('RealtimeConfig', message.config) });
              break;
            case 'packet':
              onEvent({ type: 'packet', packet: validate('RealtimePacket', message.packet) });
              break;
            case 'packet_batch':
              if (!Array.isArray(message.packets))
                throw new Error('Invalid realtime packet batch.');
              for (const packet of message.packets)
                onEvent({ type: 'packet', packet: validate('RealtimePacket', packet) });
              break;
            case 'stopped':
              if (message.job_id != null && typeof message.job_id !== 'string')
                throw new Error('Invalid final job ID.');
              onEvent({ type: 'stopped', jobId: (message.job_id as string | null) ?? null });
              close();
              break;
            case 'discarded':
              onEvent({ type: 'discarded' });
              close();
              break;
            // Live analysis failed; the server is keeping the take and sends `stopped` or `error` next.
            case 'interrupted':
              onEvent({ type: 'interrupted', error: validate('OperationError', message.error) });
              break;
            case 'error':
              onEvent({ type: 'error', error: validate('OperationError', message.error) });
              close();
              break;
            default:
              throw new Error('Unsupported realtime event.');
          }
        } catch (error) {
          fail(
            error instanceof SyntaxError
              ? new ApplicationError('CONTRACT_INVALID', 'Realtime server sent an invalid message.')
              : error
          );
        }
      };
      socket.onerror = () =>
        fail(new ApplicationError('NETWORK_ERROR', 'Realtime connection failed.'));
      socket.onclose = (event) => onEvent({ type: 'closed', code: event.code });
      return {
        isOpen: () => socket.readyState === 1,
        sendAudio: (samples) => send(samples),
        stop: () => send(JSON.stringify({ type: 'stop' })),
        discard: () => send(JSON.stringify({ type: 'discard' })),
        close,
      };
    },
  };
}
