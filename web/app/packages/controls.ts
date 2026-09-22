import { PackageInstaller, type InstallProgress } from './installer';
import { packageAssets } from './manifest';
import { registerPackageWorker } from './register';

export interface PackageControlsOptions {
  id: string;
  manifestUrl: string;
  expectedManifestSha256?: string;
  title: string;
  installer?: PackageInstaller;
  beforeRemove?: () => Promise<void>;
}

export function createPackageControls(options: PackageControlsOptions): HTMLElement {
  const installer = options.installer ?? new PackageInstaller();
  const section = document.createElement('section');
  section.className = 'mt-6 mb-6';
  const heading = Object.assign(document.createElement('h2'), { textContent: options.title, className: 'text-lg font-700' });
  const status = Object.assign(document.createElement('p'), { className: 'text-sm text-fog mt-2' });
  status.setAttribute('role', 'status');
  const progress = document.createElement('progress');
  progress.className = 'w-full mt-2';
  progress.setAttribute('aria-label', `${options.title} download`);
  progress.hidden = true;
  const actions = Object.assign(document.createElement('div'), { className: 'flex gap-2 mt-3' });
  const install = Object.assign(document.createElement('button'), { type: 'button', textContent: 'Install', className: 'btn-amber rounded-xl px-5 h-10 text-sm' });
  const cancel = Object.assign(document.createElement('button'), { type: 'button', textContent: 'Cancel', className: 'btn-ghost rounded-xl px-4 h-10 text-sm', hidden: true });
  const remove = Object.assign(document.createElement('button'), { type: 'button', textContent: 'Remove package', className: 'btn-ghost rounded-xl px-4 h-10 text-sm', hidden: true });
  actions.append(install, cancel, remove);
  section.append(heading, status, progress, actions);
  let controller: AbortController | undefined;

  const showProgress = (value: InstallProgress) => {
    progress.hidden = value.state === 'installed';
    progress.max = Math.max(1, value.totalBytes);
    progress.value = value.receivedBytes;
    status.textContent = value.state === 'verifying' ? 'Verifying package' :
      `Downloaded ${(value.receivedBytes / 1048576).toFixed(1)} of ${(value.totalBytes / 1048576).toFixed(1)} MiB`;
  };
  const refresh = async () => {
    const installed = await installer.status(options.id);
    install.hidden = Boolean(installed);
    remove.hidden = !installed;
    if (!installed) { status.textContent = 'Ready to install'; return; }
    const assets = packageAssets(installed.manifest);
    const download = assets.reduce((sum, asset) => sum + asset.size_bytes, 0);
    const unpacked = assets.reduce((sum, asset) => sum + (asset.uncompressed_size_bytes ?? asset.size_bytes), 0);
    status.textContent = `Installed · ${(download / 1048576).toFixed(1)} MiB download · ${(unpacked / 1048576).toFixed(1)} MiB unpacked files`;
  };
  install.addEventListener('click', () => {
    controller = new AbortController();
    install.disabled = true;
    cancel.hidden = false;
    status.textContent = 'Preparing offline storage';
    void (async () => {
      try {
        await registerPackageWorker();
        await installer.install(options.manifestUrl, { packageId: options.id, signal: controller!.signal, expectedManifestSha256: options.expectedManifestSha256, onProgress: showProgress });
        await refresh();
      } catch (error) {
        status.textContent = controller?.signal.aborted ? 'Download cancelled' : String(error);
        install.textContent = 'Retry';
      } finally {
        install.disabled = false;
        cancel.hidden = true;
        progress.hidden = true;
        controller = undefined;
      }
    })();
  });
  cancel.addEventListener('click', () => controller?.abort());
  remove.addEventListener('click', () => {
    remove.disabled = true;
    void (async () => { await options.beforeRemove?.(); await installer.remove(options.id); })().then(refresh).catch(error => { status.textContent = String(error); }).finally(() => { remove.disabled = false; });
  });
  void refresh().catch(error => { status.textContent = String(error); });
  return section;
}
