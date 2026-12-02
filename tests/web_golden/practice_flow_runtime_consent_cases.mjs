// Analyzer download consent cases for practice_flow.mjs: Start on a device without the runtime
// opens the consent sheet, the download's notice, the take that follows a finished download, a
// stopped download, the question shared with
// Recordings, and saved recordings that need the runtime for the exercise list. practice_flow.mjs runs
// them with its own cases; tests/test_web/test_practice_runtime_consent_js.py asserts on them.

import { IDBFactory } from 'fake-indexeddb';
import { GUIDED_EXERCISES, SAVED_REPORT, boot, drain } from './practice_flow_fixture.mjs';
import {
  absentRuntime,
  consentButton,
  downloadButton,
  downloadNotices,
  readConsent,
} from './runtime_consent_fixture.mjs';

export const RUNTIME_CONSENT_CASES = {
  // A device without the runtime: Start opens the consent sheet before a take can begin.
  // After "Download and continue" the download's notice follows it, and once the download
  // finishes the same Start begins the take.
  async runtime_download_disclosure() {
    const ctx = await boot();
    const doc = ctx.window.document;
    const runtime = absentRuntime();
    ctx.M.installDevice(runtime.device);
    const slot = ctx.ui.noticeSlot;
    await ctx.click(ctx.ui.transportBtn);
    const asked = { ...readConsent(doc), clients: ctx.clients.length };
    await ctx.click(consentButton(doc, 'Not now'));
    const declined = {
      sheet: readConsent(doc) !== null,
      clients: ctx.clients.length,
      startDisabled: ctx.ui.transportBtn.getAttribute('aria-disabled') === 'true',
    };
    await ctx.click(ctx.ui.transportBtn);
    await ctx.click(consentButton(doc, 'Download and continue'));
    const downloading = {
      notices: downloadNotices(slot),
      clients: ctx.clients.length,
      downloads: runtime.downloads.length,
    };
    runtime.progress({ state: 'downloading', receivedBytes: 11_200_000, totalBytes: 22_400_000 });
    const halfway = downloadNotices(slot);
    await ctx.click(ctx.ui.transportBtn); // a Start while it downloads
    const startDuring = {
      sheet: readConsent(doc) !== null,
      clients: ctx.clients.length,
      downloads: runtime.downloads.length,
    };
    runtime.downloads[0].finish();
    await drain();
    const finished = {
      notices: downloadNotices(slot),
      sheet: readConsent(doc) !== null,
      clients: ctx.clients.length,
    };
    return {
      asked,
      declined,
      downloading,
      halfway,
      startDuring,
      finished,
      checks: runtime.sizes.length,
    };
  },

  // A download that stops and then succeeds on Try again still goes on to the take.
  async runtime_download_retried_then_starts() {
    const ctx = await boot();
    const doc = ctx.window.document;
    const runtime = absentRuntime();
    ctx.M.installDevice(runtime.device);
    await ctx.click(ctx.ui.transportBtn);
    await ctx.click(consentButton(doc, 'Download and continue'));
    runtime.downloads[0].fail(new Error('network'));
    await drain();
    const stopped = { clients: ctx.clients.length };
    await ctx.click(downloadButton(ctx.ui.noticeSlot, 'Try again'));
    runtime.downloads[1].finish();
    await drain();
    return {
      stopped,
      finished: { notices: downloadNotices(ctx.ui.noticeSlot), clients: ctx.clients.length },
    };
  },

  async runtime_size_read_rejects_then_start_can_retry() {
    const ctx = await boot();
    const runtime = absentRuntime();
    const readSize = runtime.device.runtimeDownloadSize;
    let first = true;
    runtime.device.runtimeDownloadSize = async () => {
      if (first) {
        first = false;
        throw new ctx.window.Error('Download size unavailable');
      }
      return readSize();
    };
    ctx.M.installDevice(runtime.device);
    await ctx.click(ctx.ui.transportBtn);
    const failed = { status: ctx.ui.status.textContent, clients: ctx.clients.length };
    await ctx.click(ctx.ui.transportBtn);
    return { failed, asked: readConsent(ctx.window.document)?.title };
  },

  // Leaving Practice while the download runs: the take does not start on another page.
  async runtime_download_finishes_after_leaving_practice() {
    const ctx = await boot();
    const doc = ctx.window.document;
    const runtime = absentRuntime();
    ctx.M.installDevice(runtime.device);
    await ctx.click(ctx.ui.transportBtn);
    await ctx.click(consentButton(doc, 'Download and continue'));
    await ctx.navigate('settings');
    runtime.downloads[0].finish();
    await drain();
    return { clients: ctx.clients.length };
  },

  // A download that stops says where, with Try again, which resumes it, and Not now, after
  // which the next Start asks again.
  async runtime_download_fails() {
    const ctx = await boot();
    const doc = ctx.window.document;
    const runtime = absentRuntime();
    ctx.M.installDevice(runtime.device);
    const slot = ctx.ui.noticeSlot;
    await ctx.click(ctx.ui.transportBtn);
    await ctx.click(consentButton(doc, 'Download and continue'));
    runtime.progress({ state: 'downloading', receivedBytes: 8_000_000, totalBytes: 22_400_000 });
    runtime.progress({
      state: 'failed',
      receivedBytes: 8_000_000,
      totalBytes: 22_400_000,
      error: 'TypeError: network',
    });
    runtime.downloads[0].fail(new Error('network'));
    await drain();
    const stopped = downloadNotices(slot);
    await ctx.click(downloadButton(slot, 'Try again'));
    const retried = { notices: downloadNotices(slot), downloads: runtime.downloads.length };
    runtime.downloads[1].fail(new Error('network'));
    await drain();
    await ctx.click(downloadButton(slot, 'Not now'));
    const gaveUp = { notices: downloadNotices(slot), clients: ctx.clients.length };
    await ctx.click(ctx.ui.transportBtn);
    return {
      stopped,
      retried,
      gaveUp,
      askedAgain: readConsent(doc) !== null,
      clients: ctx.clients.length,
    };
  },

  // A question open in Practice is the one Recordings' upload waits on: one sheet, and agreeing
  // starts the upload once the download finishes, while Practice stays Ready.
  async runtime_download_asked_on_two_pages() {
    const ctx = await boot({
      ops: { startAnalysis: () => Promise.resolve({ job_id: 'job-upload' }) },
    });
    const doc = ctx.window.document;
    const runtime = absentRuntime();
    ctx.M.installDevice(runtime.device);
    const sheets = () => doc.querySelectorAll('.va-consent').length;
    await ctx.click(ctx.ui.transportBtn);
    await ctx.click(ctx.ui.transportBtn); // a second Start while Practice asks
    const practiceSheets = sheets();
    await ctx.navigate('recordings');
    const input = doc.getElementById('file-input');
    const file = new ctx.window.File(['RIFF'], 'take.wav', { type: 'audio/wav' });
    Object.defineProperty(input, 'files', { value: [file] });
    input.dispatchEvent(new ctx.window.Event('change'));
    await drain();
    const beforeAgree = { sheets: sheets(), uploads: ctx.callsOf('startAnalysis').length };
    await ctx.click(consentButton(doc, 'Download and continue'));
    const recordings = doc.getElementById('analyzer-view');
    const downloading = {
      notices: downloadNotices(recordings).length,
      uploads: ctx.callsOf('startAnalysis').length,
    };
    runtime.downloads[0].finish();
    await drain();
    return {
      practiceSheets,
      beforeAgree,
      downloading,
      after: {
        sheets: sheets(),
        notices: downloadNotices(doc).length,
        uploads: ctx.callsOf('startAnalysis').length,
        clients: ctx.clients.length,
      },
    };
  },

  // Removing the runtime in Settings takes the agreement with it: after a take on the downloaded
  // runtime, the next Start asks again.
  async runtime_removed_asks_again_at_start() {
    const ctx = await boot();
    const doc = ctx.window.document;
    const runtime = absentRuntime();
    ctx.M.installDevice(runtime.device);
    await ctx.click(ctx.ui.transportBtn);
    await ctx.click(consentButton(doc, 'Download and continue'));
    runtime.downloads[0].finish();
    await drain();
    // The Start that asked begins the take once the download finishes.
    ctx.client.cb.onStarted({});
    await drain();
    await ctx.sing([200, 200, 200]);
    ctx.clock.now += 5000;
    await ctx.click(ctx.ui.transportBtn);
    ctx.client.cb.onStopped('job-1');
    await drain();
    const firstTake = { sheet: readConsent(doc) !== null, clients: ctx.clients.length };
    await ctx.discard();
    runtime.remove();
    await ctx.click(ctx.ui.transportBtn);
    const afterRemove = { sheet: readConsent(doc) !== null, clients: ctx.clients.length };
    if (afterRemove.sheet) await ctx.click(consentButton(doc, 'Not now'));
    return { firstTake, afterRemove, downloads: runtime.downloads.length };
  },

  // A device that stores an earlier release's runtime: Start downloads this release's runtime
  // behind the download's notice without the sheet, and the take begins once it finishes.
  async earlier_runtime_updates_without_asking() {
    const ctx = await boot();
    const doc = ctx.window.document;
    const runtime = absentRuntime(320_000, { earlier: true });
    ctx.M.installDevice(runtime.device);
    const slot = ctx.ui.noticeSlot;
    await ctx.click(ctx.ui.transportBtn);
    const updating = {
      sheet: readConsent(doc) !== null,
      notices: downloadNotices(slot),
      clients: ctx.clients.length,
      downloads: runtime.downloads.length,
    };
    runtime.downloads[0].finish();
    await drain();
    return { updating, finished: { notices: downloadNotices(slot), clients: ctx.clients.length } };
  },

  // An installed runtime needs no download, so Start begins the take at once.
  async installed_runtime_starts_without_asking() {
    const ctx = await boot();
    ctx.M.installDevice({ runtimeDownloadSize: async () => 0, runtimeInstalled: async () => true });
    await ctx.click(ctx.ui.transportBtn);
    return { sheet: readConsent(ctx.window.document) !== null, clients: ctx.clients.length };
  },

  // Saved recordings on a device without the analysis runtime, as a backup
  // import leaves them: opening Practice does not ask and leaves free practice,
  // Start asks, "Not now" changes nothing, and agreeing at Start builds the list
  // once the download finishes and begins the take.
  async saved_recordings_ask_before_practice_downloads_the_runtime() {
    const libraries = [];
    const runtime = absentRuntime();
    const ctx = await boot({
      application: async (M, window) => {
        const files = new Map();
        const store = await M.openBrowserStore({
          indexedDB: new IDBFactory(),
          channel: null,
          locks: null,
          blobs: {
            async put(id, blob) {
              files.set(id, blob);
            },
            async get(id) {
              return files.get(id);
            },
            async remove(id) {
              files.delete(id);
            },
            async keys() {
              return [...files.keys()];
            },
          },
        });
        // The store accepts only plain objects of the page's realm, and the
        // harness's structuredClone (Node's) returns objects of Node's realm.
        const nodeClone = window.structuredClone;
        window.structuredClone = (value) => window.JSON.parse(JSON.stringify(value));
        const provenance = {
          settings: {},
          config: { goal_profile: 'feminine' },
          profile: { key: 'feminine' },
          runtime: { id: 'praat', version: '1' },
          models: [],
        };
        await store.createJob(
          { id: 'one', status: 'queued' },
          new window.Blob(['recording'], { type: 'audio/wav' }),
          provenance
        );
        const claim = await store.claimJob('one', 'tab');
        await store.completeJob('one', claim.generation, 'tab', {
          id: 'one',
          filename: 'voice.wav',
          label: null,
          timestamp: '2026-09-22T00:00:00Z',
          has_audio: true,
          result: SAVED_REPORT,
        });
        await store.putSetting('app-config', window.JSON.parse('{"goal_profile_chosen": true}'));
        window.structuredClone = nodeClone;
        M.installDevice(runtime.device);
        const unused = async () => {
          throw new Error('no analysis in this case');
        };
        return M.createBrowserApplication({
          store,
          identity: { id: 'absent-runtime', version: '1' },
          runtime: { analyze: unused, presentReport: unused, cancel() {}, dispose() {} },
          exercises: async (reports) => {
            libraries.push(reports.length);
            return GUIDED_EXERCISES;
          },
        });
      },
    });
    await drain();
    const doc = ctx.window.document;
    const exercises = () => ctx.ui.exerciseSelect.options.length - 1;
    const opened = {
      sheet: readConsent(doc) !== null,
      libraries: [...libraries],
      exercises: exercises(),
    };
    await ctx.click(ctx.ui.transportBtn);
    const startAsked = {
      sheets: doc.querySelectorAll('.va-consent').length,
      clients: ctx.clients.length,
    };
    await ctx.click(consentButton(doc, 'Not now'));
    const declined = {
      sheet: readConsent(doc) !== null,
      libraries: [...libraries],
      exercises: exercises(),
      clients: ctx.clients.length,
    };
    await ctx.click(ctx.ui.transportBtn);
    await ctx.click(consentButton(doc, 'Download and continue'));
    runtime.downloads[0].finish();
    await drain();
    const agreed = {
      libraries: [...libraries],
      exercises: exercises(),
      clients: ctx.clients.length,
    };
    return { opened, startAsked, declined, agreed };
  },
};
