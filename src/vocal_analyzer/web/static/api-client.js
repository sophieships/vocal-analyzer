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
    listProfiles: () => url('/profiles'),
    listReferences: () => url('/references'),
    createReference: () => url('/references'),
    deleteReference: (name) => url('/references/' + encodeURIComponent(name)),
    getDocsLinks: () => url('/docs-links'),
    getEvidenceStatus: () => url('/evidence-status'),
    listExercises: () => url('/exercises'),
    getPromInstrument: () => url('/prom/tvq-mtf'),
    listPromResponses: () => url('/prom/tvq-mtf/responses'),
    createPromResponse: () => url('/prom/tvq-mtf/responses'),
    getPromTrends: () => url('/prom/tvq-mtf/trends'),
    getJobEvents: (jobId) => url('/jobs/' + jobId + '/events'),
    getJob: (jobId) => url('/jobs/' + jobId),
    getJobAudio: (jobId) => url('/jobs/' + jobId + '/audio'),
    listSessions: (cursor) => url('/sessions?limit=50' + (cursor ? '&cursor=' + encodeURIComponent(cursor) : '')),
    getSession: (sessionId) => url('/sessions/' + sessionId),
    getSessionAudio: (sessionId) => url('/sessions/' + sessionId + '/audio'),
    rerunSession: (sessionId) => url('/sessions/' + sessionId + '/jobs'),
    deleteSession: (sessionId) => url('/sessions/' + sessionId),
    listeningStimuli: () => url('/listening-tests/stimuli'),
    createListeningSession: () => url('/listening-tests/sessions'),
    getListeningSession: (sessionId) => url('/listening-tests/sessions/' + sessionId),
    communityListeningStatus: () => url('/listening-tests/community/status'),
    createCommunityListeningSession: () => url('/listening-tests/community/sessions'),
    createListeningRating: (sessionId, trialId) => (
      url('/listening-tests/sessions/' + sessionId
        + '/trials/' + encodeURIComponent(trialId) + '/ratings')
    ),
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
