import { application } from '../../../../web/app/application/bootstrap';

(function (root) {
  function watchJob(jobId, handlers = {}) {
    if (typeof EventSource === 'undefined') return null;
    return application.watchJob(jobId, event => {
      if (event.type === 'progress') handlers.onProgress?.(event.progress);
      else if (event.type === 'done') handlers.onDone?.();
      else if (event.type === 'reconnecting') handlers.onError?.({ transient: true });
      else if (event.error.code === 'CONNECTION_LOST') handlers.onError?.({ exhausted: true });
      else handlers.onError?.({ message: event.error.message, payload: event.error });
    }, { maxReconnects: handlers.maxReconnects });
  }
  root.vaJobEvents = { watchJob };
})(typeof window !== 'undefined' ? window : globalThis);
