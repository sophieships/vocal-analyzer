import { APP_CANCELED } from '../shared/cancellation';
import { setControlLocked } from '../shared/control-lock';
import { PackageDamagedError, PackageInstaller, type InstallProgress } from './installer';
import { PackageInUseError, PackageUnsupportedError, WorkerControlError } from './errors';
import { errorMessage } from '../shared/dom-helpers';
import { damagedPackageText, formatBytes, packageInUseText, packageSizes } from './device-logic';
import { registerPackageWorker } from './register';

export interface PackageControlsOptions {
  id: string;
  /** Where to install the package from. Without it only Remove is offered. */
  manifestUrl?: string;
  expectedManifestSha256?: string;
  /** The package's name: the controls' heading and the download bar's label. */
  title: string;
  /** False when the section around the controls already names the package, so they have no heading. */
  heading?: boolean;
  installer?: PackageInstaller;
  /**
   * Removes the package and says whether it did: false when the person kept it (a confirm's Keep
   * it, an undo bar's Undo). Without it the installer removes it.
   */
  remove?: () => Promise<boolean>;
  /** Called after an install or removal succeeds. */
  onChange?: () => void;
}

/** The controls, and the first read of the package's status, which settles once they show it. */
export function createPackageControls(options: PackageControlsOptions): {
  element: HTMLElement;
  ready: Promise<void>;
} {
  const installer = options.installer ?? new PackageInstaller();
  const section = document.createElement('section');
  section.className = 'va-package-controls';
  const heading = Object.assign(document.createElement('h2'), { textContent: options.title });
  const status = document.createElement('p');
  status.setAttribute('role', 'status');
  const progress = document.createElement('progress');
  progress.setAttribute('aria-label', `${options.title} download`);
  progress.hidden = true;
  const actions = Object.assign(document.createElement('div'), {
    className: 'va-package-controls__actions',
  });
  const install = Object.assign(document.createElement('button'), {
    type: 'button',
    textContent: 'Install',
    className: 'btn-ghost',
  });
  const cancel = Object.assign(document.createElement('button'), {
    type: 'button',
    textContent: 'Cancel',
    className: 'btn-ghost',
    hidden: true,
  });
  const remove = Object.assign(document.createElement('button'), {
    type: 'button',
    textContent: 'Remove',
    className: 'btn-ghost',
    hidden: true,
  });
  actions.append(install, cancel, remove);
  if (options.heading === false) section.append(status, progress, actions);
  else section.append(heading, status, progress, actions);
  let controller: AbortController | undefined;
  const { manifestUrl } = options;

  const showProgress = (value: InstallProgress) => {
    progress.hidden = value.state === 'installed';
    progress.max = Math.max(1, value.totalBytes);
    progress.value = value.receivedBytes;
    status.textContent =
      value.state === 'verifying'
        ? 'Verifying the download'
        : `Downloaded ${formatBytes(value.receivedBytes)} of ${formatBytes(value.totalBytes)}`;
  };
  // A status read can finish after a later one that began after an install or removal; only the
  // latest read may write, or the controls keep showing the state from before the change.
  let latestRefresh = 0;
  const refresh = async () => {
    const call = ++latestRefresh;
    let installed;
    try {
      installed = await installer.status(options.id);
    } catch (error) {
      if (call !== latestRefresh) return;
      if (!(error instanceof PackageDamagedError)) throw error;
      install.hidden = true;
      remove.hidden = false;
      status.textContent = damagedPackageText();
      return;
    }
    if (call !== latestRefresh) return;
    install.hidden = Boolean(installed) || !manifestUrl;
    remove.hidden = !installed;
    if (!installed) {
      status.textContent = manifestUrl ? 'Ready to install' : 'Removed';
      return;
    }
    const { download, unpacked } = packageSizes(installed.manifest);
    status.textContent = `Installed. ${formatBytes(download)} download, ${formatBytes(unpacked)} on this device.`;
  };
  install.addEventListener('click', () => {
    if (!manifestUrl) return;
    controller = new AbortController();
    setControlLocked(install, true);
    cancel.hidden = false;
    status.textContent = 'Preparing offline storage';
    void (async () => {
      try {
        await registerPackageWorker();
        await installer.install(manifestUrl, {
          packageId: options.id,
          signal: controller.signal,
          expectedManifestSha256: options.expectedManifestSha256,
          onProgress: showProgress,
        });
        await refresh();
        options.onChange?.();
      } catch (error) {
        if (controller?.signal.aborted) status.textContent = 'Download canceled';
        else {
          // The installer's messages are written for developers; the row says what happened.
          console.error(`${options.title} install failed`, error);
          status.textContent = installFailedText(error);
        }
        install.textContent = 'Retry';
        // Retrying in a browser that lacks a capability cannot help (SYSTEM-STATES.md).
        install.hidden = error instanceof PackageUnsupportedError;
      } finally {
        setControlLocked(install, false);
        cancel.hidden = true;
        progress.hidden = true;
        controller = undefined;
      }
    })();
  });
  cancel.addEventListener('click', () => controller?.abort(APP_CANCELED));
  remove.addEventListener('click', () => {
    setControlLocked(remove, true);
    const removePackage = options.remove ?? (() => installer.remove(options.id).then(() => true));
    void removePackage()
      .then(async (removed) => {
        if (removed) {
          await refresh();
          options.onChange?.();
        }
      })
      .catch((error) => {
        status.textContent =
          error instanceof PackageInUseError ? packageInUseText() : errorMessage(error);
      })
      .finally(() => {
        setControlLocked(remove, false);
      });
  });
  const ready = refresh().catch((error) => {
    status.textContent = errorMessage(error);
  });
  return { element: section, ready };
}

/** What a failed install says on the row: what happened, and what the person can do about it. */
function installFailedText(error: unknown): string {
  if (error instanceof DOMException && error.name === 'QuotaExceededError')
    return 'This browser has no room for the download. Free some space, then press Retry.';
  if (error instanceof PackageUnsupportedError)
    return 'This browser cannot install this download. Use a current version of Chrome, Firefox or Safari.';
  if (error instanceof WorkerControlError) return 'Reload the page, then press Install.';
  return 'The download failed. Check your connection and free space, then press Retry.';
}
