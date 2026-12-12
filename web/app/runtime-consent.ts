import { errorMessage } from './shared/dom-helpers';
export function analyzerCheckError(error: unknown) {
  return "Couldn't check the analyzer: " + errorMessage(error);
}

// Both hosts ship their analyzer. Only optional models require a download.
export function runtimeUsableWithoutAsking() {
  return Promise.resolve(true);
}
export function confirmRuntimeDownload(
  _place: (notice: HTMLElement) => void,
  signal?: AbortSignal
) {
  return Promise.resolve(!signal?.aborted);
}
