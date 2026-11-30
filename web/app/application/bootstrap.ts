import { createHttpApplication } from './http';
import { createBrowserApplication, type BrowserApplication } from './browser';
import { openBrowserContext } from './browser-bootstrap';
import type { ApplicationOperations } from './operations';
import type { DeviceOperations } from './device';
import { applicationMode } from './mode';
import { withSampleRecording } from '../adapters/sample-recording';

export function installApplication(operations: ApplicationOperations): void {
  application = operations;
}
const browserContext =
  applicationMode === 'browser'
    ? openBrowserContext((file, settings, mode, label, recordId) =>
        browserApplication!.finalizeRecording(file, settings, mode, label, recordId)
      )
    : null;
const browserApplication: BrowserApplication | null = browserContext
  ? createBrowserApplication(browserContext)
  : null;
/** Browser-only storage, backup and package operations; null in the native build. */
export let device: (() => Promise<DeviceOperations>) | null = browserContext
  ? () => browserContext.then((context) => context.device)
  : null;
export function installDevice(
  operations: DeviceOperations | Promise<DeviceOperations> | null
): void {
  device = operations ? async () => operations : null;
}
export let application: ApplicationOperations & Partial<Pick<BrowserApplication, 'dispose'>> =
  withSampleRecording(browserApplication ?? createHttpApplication());
