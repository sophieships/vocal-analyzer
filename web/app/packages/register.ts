import workerUrl from './service-worker.ts?worker&url';
import { parseShellManifest } from './manifest';

export async function registerPackageWorker(): Promise<ServiceWorkerRegistration> {
  if (!('serviceWorker' in navigator)) throw new Error('Offline packages require service worker support');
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
          else reject(new Error('Offline application installation failed; retry with a stable connection and available storage'));
        }
      };
      installing.addEventListener('statechange', changed);
      changed();
    });
  }
  await navigator.serviceWorker.ready;
  if (!navigator.serviceWorker.controller) {
    await new Promise<void>(resolve => navigator.serviceWorker.addEventListener('controllerchange', () => resolve(), { once: true }));
  }
  return registration;
}
