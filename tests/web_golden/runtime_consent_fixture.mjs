// The browser build's analysis runtime as the consent flow sees it: a device without the runtime
// whose download each case finishes or fails by hand and whose runtime a case can remove, as
// Settings does, and readers for the consent sheet and the
// download's notices.

/**
 * A device reporting `size` bytes to download until a download finishes. With `earlier` it stores
 * an earlier release's runtime, so the download is an update.
 */
export function absentRuntime(size = 22_400_000, { earlier = false } = {}) {
  const listeners = new Set();
  const downloads = [];
  const sizes = [];
  let installed = false;
  return {
    /** One entry per size read. */
    sizes,
    /** One per download started: finish() installs the runtime, fail(error) stops it. */
    downloads,
    device: {
      runtimeDownloadSize: async () => {
        sizes.push(1);
        return installed ? 0 : size;
      },
      runtimeInstalled: async () => installed,
      earlierRuntimeStored: async () => earlier,
      watchRuntimeDownload(listener) {
        listeners.add(listener);
        return () => listeners.delete(listener);
      },
      downloadRuntime: () =>
        new Promise((resolve, reject) => {
          downloads.push({
            finish() {
              installed = true;
              resolve();
            },
            fail: reject,
          });
        }),
    },
    /** Removes the installed runtime, as Settings' Remove does. */
    remove() {
      installed = false;
    },
    /** Reports download progress to every watcher, as the installer does. */
    progress(update) {
      for (const listener of listeners) listener({ id: 'runtime', ...update });
    },
  };
}

/** The open consent sheet as the person reads it, or null. */
export function readConsent(doc) {
  const sheet = doc.querySelector('.va-consent');
  if (!sheet) return null;
  return {
    label: sheet.getAttribute('aria-label'),
    title: sheet.querySelector('.va-sheet__title').textContent,
    facts: [...sheet.querySelectorAll('dl > div')].map((row) => [
      row.querySelector('dt').textContent,
      row.querySelector('dd').textContent,
    ]),
    buttons: [...sheet.querySelectorAll('button')].map((b) => b.textContent),
    focused: doc.activeElement.textContent,
  };
}

/** A button of the open consent sheet. */
export function consentButton(doc, label) {
  const button = [...doc.querySelectorAll('.va-consent button')].find(
    (b) => b.textContent === label
  );
  if (!button) throw new Error(`no "${label}" in an open consent sheet`);
  return button;
}

/** The download's notices under `root` as [kind, title, caption, buttons]. */
export function downloadNotices(root) {
  return [...root.querySelectorAll('.va-notice')]
    .filter((n) =>
      /^(Downloading the analyzer|The download stopped)/.test(
        n.querySelector('.va-notice__title').textContent
      )
    )
    .map((n) => [
      [...n.classList].find((c) => c.startsWith('va-notice--')).slice('va-notice--'.length),
      n.querySelector('.va-notice__title').textContent,
      n.querySelector('.va-notice__caption')?.textContent ?? null,
      [...n.querySelectorAll('button')].map((b) => b.textContent),
    ]);
}

/** A button of the download's notice under `root`. */
export function downloadButton(root, label) {
  const button = [...root.querySelectorAll('.va-notice button')].find(
    (b) => b.textContent === label
  );
  if (!button) throw new Error(`no "${label}" on a download notice`);
  return button;
}
