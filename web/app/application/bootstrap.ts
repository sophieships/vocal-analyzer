import { createHttpApplication } from './http';
import type { ApplicationOperations } from './operations';

declare global {
  interface Window {
    vaAuthFetch: {
      getKey(window: Window): string | null;
      authErrorMessage(status: number): string | null;
    };
  }
}
export function installApplication(operations: ApplicationOperations): void {
  application = operations;
}
export let application: ApplicationOperations = createHttpApplication({
  fetch: (input, init) => window.fetch(input, init),
  eventSource: (url) => new EventSource(url),
  webSocket: (url, protocols) => new WebSocket(url, protocols),
  origin: window.location.origin,
  authKey: () => window.vaAuthFetch.getKey(window),
  authError: (status) => window.vaAuthFetch.authErrorMessage(status),
});
