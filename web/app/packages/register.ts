import workerUrl from './service-worker.ts?worker&url';

export async function registerPackageWorker(): Promise<ServiceWorkerRegistration> {
  if (!('serviceWorker' in navigator)) throw new Error('Offline packages require service worker support');
  const response = await fetch('/shell-manifest.json', { cache: 'no-store' });
  if (!response.ok) throw new Error('Application shell inventory unavailable');
  const manifest = await response.json() as { version?: unknown };
  if (typeof manifest.version !== 'string' || !/^[a-f0-9]{64}$/.test(manifest.version)) throw new Error('Invalid application shell version');
  const url = new URL(workerUrl, location.origin);
  url.searchParams.set('version', manifest.version);
  const registration = await navigator.serviceWorker.register(url, { type: 'module', scope: '/' });
  await navigator.serviceWorker.ready;
  if (!navigator.serviceWorker.controller) {
    await new Promise<void>(resolve => navigator.serviceWorker.addEventListener('controllerchange', () => resolve(), { once: true }));
  }
  return registration;
}
