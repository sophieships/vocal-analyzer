import workerUrl from './service-worker.ts?worker&url';
import { parseShellManifest } from './manifest';
import { PackageUnsupportedError, WorkerControlError } from './errors';

const CONTROL_TIMEOUT_MS = 10_000;

export async function registerPackageWorker(): Promise<ServiceWorkerRegistration> {
  if (!('serviceWorker' in navigator))
    throw new PackageUnsupportedError('Offline packages require service worker support');
  const response = await fetch('/shell-manifest.json', { cache: 'no-store' });
  if (!response.ok) throw new Error('Application shell inventory unavailable');
  const manifest = parseShellManifest(await response.json());
  const url = new URL(workerUrl, location.origin);
  url.searchParams.set('version', manifest.version);
  const registration = await navigator.serviceWorker.register(url, { type: 'module', scope: '/' });
  if (!registration.active && registration.installing) {
    const installing = registration.installing;
    await new Promise<void>((resolve, reject) => {
      const changed = () => {
        if (installing.state === 'activated' || installing.state === 'redundant') {
          installing.removeEventListener('statechange', changed);
          if (installing.state === 'activated') resolve();
          else
            reject(
              new Error(
                'Offline application installation failed; retry with a stable connection and available storage'
              )
            );
        }
      };
      installing.addEventListener('statechange', changed);
      changed();
    });
  }
  const active = (await navigator.serviceWorker.ready).active;
  if (!navigator.serviceWorker.controller) {
    // A page loaded without the worker (the first visit, or a hard reload, which bypasses it)
    // is not controlled until the active worker claims it. Installed packages are served only
    // through the worker.
    const controlled = new Promise<void>((resolve) =>
      navigator.serviceWorker.addEventListener('controllerchange', () => resolve(), { once: true })
    );
    active?.postMessage({ type: 'claim' });
    let timer: ReturnType<typeof setTimeout> | undefined;
    const timeout = new Promise<never>((_, reject) => {
      timer = setTimeout(() => reject(new WorkerControlError()), CONTROL_TIMEOUT_MS);
    });
    try {
      await Promise.race([controlled, timeout]);
    } finally {
      clearTimeout(timer);
    }
  }
  return registration;
}
