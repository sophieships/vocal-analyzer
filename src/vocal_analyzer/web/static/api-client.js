(function () {
  const API_PREFIX = '/api/v1';

  function url(path) {
    return API_PREFIX + path;
  }

  function benchmarkUrl(path) {
    return url('/benchmarks' + path);
  }

  function websocketUrl(path) {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    return protocol + '//' + window.location.host + API_PREFIX + path;
  }

  window.apiClient = {
    url,
    benchmarkUrl,
    websocketUrl,
    uploadAnalysis: () => url('/jobs'),
    realtimeWebSocket: () => websocketUrl('/realtime/ws'),
    getConfig: () => url('/config'),
    authStatus: () => url('/auth'),
    authCheck: () => url('/auth/check'),
    uiCatalog: () => url('/ui/catalog'),
    listProfiles: () => url('/profiles'),
    listReferences: () => url('/references'),
    createReference: () => url('/references'),
    deleteReference: (name) => url('/references/' + encodeURIComponent(name)),
    getDocsLinks: () => url('/docs-links'),
    getEvidenceStatus: () => url('/evidence-status'),
    listExercises: () => url('/exercises'),
    practiceRecords: () => url('/practice-records'),
    deletePracticeRecord: (recordId) => url('/practice-records/' + encodeURIComponent(recordId)),
    getJobEvents: (jobId) => url('/jobs/' + jobId + '/events'),
    getJob: (jobId) => url('/jobs/' + jobId),
    getJobAudio: (jobId) => url('/jobs/' + jobId + '/audio'),
    targets: () => url("/targets"),
    listSessions: (cursor) => url('/sessions?limit=50' + (cursor ? '&cursor=' + encodeURIComponent(cursor) : '')),
    similarityTrajectory: (reference = 'earliest') => (
      url('/sessions/similarity-trajectory?reference=' + encodeURIComponent(reference))
    ),
    getSession: (sessionId) => url('/sessions/' + sessionId),
    getSessionAudio: (sessionId) => url('/sessions/' + sessionId + '/audio'),
    analyzeHeldJob: (jobId) => url('/jobs/' + jobId + '/analyze'),
    rerunSession: (sessionId) => url('/sessions/' + sessionId + '/jobs'),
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
