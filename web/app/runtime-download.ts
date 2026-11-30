import { runtimeDownloadStatus } from './packages/device-logic';
import type { DeviceOperations } from './application/device';

/**
 * Shows the analysis runtime download in a status element. The download starts on the first
 * analysis, report or target lookup, which can happen on any surface.
 */
export function showRuntimeDownload(
  operations: Pick<DeviceOperations, 'watchRuntimeDownload'>,
  status: Pick<HTMLElement, 'textContent'>
): () => void {
  let shown: string | null = null;
  return operations.watchRuntimeDownload((progress) => {
    const text = runtimeDownloadStatus(progress);
    // Clear only this function's own text, never a status another surface wrote since.
    if (text === null) {
      if (shown !== null && status.textContent === shown) status.textContent = '';
    } else status.textContent = text;
    shown = text;
  });
}
