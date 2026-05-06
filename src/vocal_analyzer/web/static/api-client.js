(function () {
  const API_PREFIX = '/api/v1';

  function url(path) {
    return API_PREFIX + path;
  }

  function benchmarkUrl(path) {
    return url('/benchmarks' + path);
  }

  window.apiClient = {
    url,
    benchmarkUrl,
    uploadAnalysis: () => url('/upload'),
    getConfig: () => url('/config'),
    listProfiles: () => url('/profiles'),
    listReferences: () => url('/references'),
    createReference: () => url('/references'),
    deleteReference: (name) => url('/references/' + encodeURIComponent(name)),
    getDocsLinks: () => url('/docs-links'),
    getJobStatus: (jobId) => url('/status/' + jobId),
    getJobEvents: (jobId) => url('/jobs/' + jobId + '/events'),
    getJobResult: (jobId) => url('/result/' + jobId),
    getJobAudio: (jobId) => url('/audio/' + jobId),
    listSessions: () => url('/sessions'),
    getSession: (sessionId) => url('/sessions/' + sessionId),
    getSessionAudio: (sessionId) => url('/sessions/' + sessionId + '/audio'),
    rerunSession: (sessionId) => url('/sessions/' + sessionId + '/rerun'),
    deleteSession: (sessionId) => url('/sessions/' + sessionId),
    benchmarkHistory: () => benchmarkUrl('/history?limit=200'),
    benchmarkRun: (runId) => benchmarkUrl('/runs/' + runId),
    benchmarkRunResults: (runId) => benchmarkUrl('/runs/' + runId + '/results'),
    benchmarkPerfHistory: () => benchmarkUrl('/perf/history?limit=50'),
    benchmarkTolerances: () => benchmarkUrl('/tolerances'),
    benchmarkCompare: (metric, runIds) => (
      benchmarkUrl('/compare?metric=' + encodeURIComponent(metric)
        + '&run_ids=' + encodeURIComponent(runIds.join(',')))
    ),
  };
}());
