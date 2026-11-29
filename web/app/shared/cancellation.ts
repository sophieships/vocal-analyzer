export const APP_CANCELED = new DOMException('The app canceled the operation.', 'AbortError');

export function combineAbortSignals(first: AbortSignal, second: AbortSignal) {
  const controller = new AbortController();
  const abortFirst = () => controller.abort(first.reason);
  const abortSecond = () => controller.abort(second.reason);
  if (first.aborted) abortFirst();
  else if (second.aborted) abortSecond();
  else {
    first.addEventListener('abort', abortFirst, { signal: controller.signal });
    second.addEventListener('abort', abortSecond, { signal: controller.signal });
  }
  return {
    signal: controller.signal,
    dispose() {
      first.removeEventListener('abort', abortFirst);
      second.removeEventListener('abort', abortSecond);
    },
  };
}
