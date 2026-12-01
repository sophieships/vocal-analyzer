// Analyzer download consent cases for practice_flow.mjs: Start on a device without the runtime
// begins the take without asking, and Save asks before the take's analysis: the consent sheet,
// the download's notice, the save that follows a finished download, a stopped download, the
// question shared with Recordings, and saved recordings that need the runtime for the exercise
// list, which the picker offers to download. practice_flow.mjs runs them with its own cases;
// tests/test_web/test_practice_runtime_consent_js.py asserts on them.

import { IDBFactory } from 'fake-indexeddb';
import { GUIDED_EXERCISES, SAVED_REPORT, boot, drain, text } from './practice_flow_fixture.mjs';
import {
  absentRuntime,
  consentButton,
  downloadButton,
  downloadNotices,
  readConsent,
} from './runtime_consent_fixture.mjs';

// What the take's save has done so far: the practice records created and the analyses submitted.
function saved(ctx) {
  return {
    records: ctx.callsOf('createPracticeRecord').length,
    analyses: ctx.callsOf('submitHeldJob').length,
  };
}

// The recap's two decisions, and whether the recap still shows.
function recap(ctx) {
  return {
    recap: !ctx.ui.recapPanel.hidden,
    saveDisabled: ctx.ui.saveBtn.disabled,
    discardDisabled: ctx.ui.discardBtn.disabled,
  };
}

// A device whose store holds one saved recording and has no runtime. Each exercise list built
// from the recordings pushes the number of reports it read to `libraries`.
function bootWithSavedRecording(runtime, libraries) {
  return boot({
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
}

// The picker's offer while the exercise list waits for the analyzer: its caption and button, or
// null while it is hidden.
function offer(ctx) {
  return ctx.ui.analyzerBtn.hidden
    ? null
    : [text(ctx.ui.analyzerCaption), text(ctx.ui.analyzerBtn)];
}

export const RUNTIME_CONSENT_CASES = {
  // A device without the runtime: Start begins the take without reading the download size, and
  // nothing downloads.
  async start_needs_no_analyzer() {
    const ctx = await boot();
    const runtime = absentRuntime();
    ctx.M.installDevice(runtime.device);
    await ctx.click(ctx.ui.transportBtn);
    return {
      sheet: readConsent(ctx.window.document) !== null,
      clients: ctx.clients.length,
      checks: runtime.sizes.length,
      downloads: runtime.downloads.length,
    };
  },

  // Save on a device without the runtime opens the consent sheet before anything is saved. Not
  // now leaves the recap as it was. After "Download and continue" the download's notice follows
  // it, and once the download finishes the take is saved and analyzed.
  async save_asks_before_the_first_analysis() {
    const ctx = await boot();
    const doc = ctx.window.document;
    const runtime = absentRuntime();
    ctx.M.installDevice(runtime.device);
    const slot = ctx.ui.noticeSlot;
    await ctx.takeToRecap();
    await ctx.click(ctx.ui.saveBtn);
    const asked = { ...readConsent(doc), ...saved(ctx) };
    await ctx.click(consentButton(doc, 'Not now'));
    const declined = {
      sheet: readConsent(doc) !== null,
      ...saved(ctx),
      ...recap(ctx),
      saveFocused: doc.activeElement === ctx.ui.saveBtn,
    };
    await ctx.click(ctx.ui.saveBtn);
    await ctx.click(consentButton(doc, 'Download and continue'));
    const downloading = {
      notices: downloadNotices(slot),
      ...saved(ctx),
      ...recap(ctx),
      downloads: runtime.downloads.length,
    };
    runtime.progress({ state: 'downloading', receivedBytes: 11_200_000, totalBytes: 22_400_000 });
    const halfway = downloadNotices(slot);
    runtime.downloads[0].finish();
    await drain();
    const finished = {
      notices: downloadNotices(slot),
      sheet: readConsent(doc) !== null,
      ...saved(ctx),
      status: text(ctx.ui.status),
    };
    return { asked, declined, downloading, halfway, finished, checks: runtime.sizes.length };
  },

  // A download that stops and then succeeds on Try again still saves the take.
  async runtime_download_retried_then_saves() {
    const ctx = await boot();
    const doc = ctx.window.document;
    const runtime = absentRuntime();
    ctx.M.installDevice(runtime.device);
    await ctx.takeToRecap();
    await ctx.click(ctx.ui.saveBtn);
    await ctx.click(consentButton(doc, 'Download and continue'));
    runtime.downloads[0].fail(new Error('network'));
    await drain();
    const stopped = saved(ctx);
    await ctx.click(downloadButton(ctx.ui.noticeSlot, 'Try again'));
    runtime.downloads[1].finish();
    await drain();
    return {
      stopped,
      finished: { notices: downloadNotices(ctx.ui.noticeSlot), ...saved(ctx) },
    };
  },

  // A size read that fails says so under Save, which asks on the next press.
  async runtime_size_read_rejects_then_save_can_retry() {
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
    await ctx.takeToRecap();
    await ctx.click(ctx.ui.saveBtn);
    const failed = {
      saveError: text(ctx.ui.saveError),
      saveFocused: ctx.window.document.activeElement === ctx.ui.saveBtn,
      ...saved(ctx),
      ...recap(ctx),
    };
    await ctx.click(ctx.ui.saveBtn);
    return { failed, asked: readConsent(ctx.window.document)?.title };
  },

  // Leaving Practice while the download runs: the take the person agreed to save is saved anyway.
  async runtime_download_finishes_after_leaving_practice() {
    const ctx = await boot();
    const doc = ctx.window.document;
    const runtime = absentRuntime();
    ctx.M.installDevice(runtime.device);
    await ctx.takeToRecap();
    await ctx.click(ctx.ui.saveBtn);
    await ctx.click(consentButton(doc, 'Download and continue'));
    await ctx.navigate('settings');
    runtime.downloads[0].finish();
    await drain();
    return saved(ctx);
  },

  // A download that stops says where, with Try again, which resumes it, and Not now, after
  // which the recap is as it was and the next Save asks again.
  async runtime_download_fails() {
    const ctx = await boot();
    const doc = ctx.window.document;
    const runtime = absentRuntime();
    ctx.M.installDevice(runtime.device);
    const slot = ctx.ui.noticeSlot;
    await ctx.takeToRecap();
    await ctx.click(ctx.ui.saveBtn);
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
    const gaveUp = { notices: downloadNotices(slot), ...saved(ctx), ...recap(ctx) };
    await ctx.click(ctx.ui.saveBtn);
    return { stopped, retried, gaveUp, askedAgain: readConsent(doc) !== null, ...saved(ctx) };
  },

  // Leaving Practice while Save's question is open answers it Not now, as leaving a page closes
  // every sheet, and the take stays unsaved in the recap. A download Save started is the one
  // Recordings' upload waits on: no second sheet, the download's notice moves to Recordings, and
  // once it finishes the upload starts and the take is saved.
  async runtime_download_asked_on_two_pages() {
    const ctx = await boot({
      ops: { startAnalysis: () => Promise.resolve({ job_id: 'job-upload' }) },
    });
    const doc = ctx.window.document;
    const runtime = absentRuntime();
    ctx.M.installDevice(runtime.device);
    const sheets = () => doc.querySelectorAll('.va-consent').length;
    await ctx.takeToRecap();
    await ctx.click(ctx.ui.saveBtn);
    await ctx.click(ctx.ui.saveBtn); // a second Save while Practice asks
    const practiceSheets = sheets();
    await ctx.navigate('recordings');
    await ctx.navigate('practice');
    const left = { sheets: sheets(), ...saved(ctx), ...recap(ctx) };
    await ctx.click(ctx.ui.saveBtn);
    await ctx.click(consentButton(doc, 'Download and continue'));
    await ctx.navigate('recordings');
    const input = doc.getElementById('file-input');
    const file = new ctx.window.File(['RIFF'], 'take.wav', { type: 'audio/wav' });
    Object.defineProperty(input, 'files', { value: [file] });
    input.dispatchEvent(new ctx.window.Event('change'));
    await drain();
    const recordings = doc.getElementById('analyzer-view');
    const uploading = {
      sheets: sheets(),
      notices: downloadNotices(recordings).length,
      uploads: ctx.callsOf('startAnalysis').length,
      ...saved(ctx),
    };
    runtime.downloads[0].finish();
    await drain();
    return {
      practiceSheets,
      left,
      uploading,
      after: {
        notices: downloadNotices(doc).length,
        uploads: ctx.callsOf('startAnalysis').length,
        ...saved(ctx),
        downloads: runtime.downloads.length,
      },
    };
  },

  // Removing the runtime in Settings takes the agreement with it: after a take saved on the
  // downloaded runtime, the next take's Save asks again.
  async runtime_removed_asks_again_at_save() {
    const ctx = await boot();
    const doc = ctx.window.document;
    const runtime = absentRuntime();
    ctx.M.installDevice(runtime.device);
    await ctx.takeToRecap();
    await ctx.click(ctx.ui.saveBtn);
    await ctx.click(consentButton(doc, 'Download and continue'));
    runtime.downloads[0].finish();
    await drain();
    const firstTake = saved(ctx);
    runtime.remove();
    await ctx.takeToRecap({ jobId: 'job-2' });
    await ctx.click(ctx.ui.saveBtn);
    const afterRemove = { sheet: readConsent(doc) !== null, ...saved(ctx) };
    if (afterRemove.sheet) await ctx.click(consentButton(doc, 'Not now'));
    return { firstTake, afterRemove, downloads: runtime.downloads.length };
  },

  // A device that stores an earlier release's runtime: Save downloads this release's runtime
  // behind the download's notice without the sheet, and the take is saved once it finishes.
  async earlier_runtime_updates_without_asking() {
    const ctx = await boot();
    const doc = ctx.window.document;
    const runtime = absentRuntime(320_000, { earlier: true });
    ctx.M.installDevice(runtime.device);
    const slot = ctx.ui.noticeSlot;
    await ctx.takeToRecap();
    await ctx.click(ctx.ui.saveBtn);
    const updating = {
      sheet: readConsent(doc) !== null,
      notices: downloadNotices(slot),
      ...saved(ctx),
      downloads: runtime.downloads.length,
    };
    runtime.downloads[0].finish();
    await drain();
    return { updating, finished: { notices: downloadNotices(slot), ...saved(ctx) } };
  },

  // An installed runtime needs no download, so Save saves the take at once.
  async installed_runtime_saves_without_asking() {
    const ctx = await boot();
    ctx.M.installDevice({ runtimeDownloadSize: async () => 0, runtimeInstalled: async () => true });
    await ctx.takeToRecap();
    await ctx.click(ctx.ui.saveBtn);
    return { sheet: readConsent(ctx.window.document) !== null, ...saved(ctx) };
  },

  // Saved recordings on a device without the analysis runtime, as a backup import leaves them:
  // opening Practice does not ask and leaves free practice, Start begins the take without asking,
  // Save asks, "Not now" changes nothing, and agreeing at Save builds the list once the download
  // finishes and saves the take.
  async saved_recordings_wait_for_the_download_save_asks_for() {
    const libraries = [];
    const runtime = absentRuntime();
    const ctx = await bootWithSavedRecording(runtime, libraries);
    await drain();
    const doc = ctx.window.document;
    const exercises = () => ctx.ui.exerciseSelect.options.length - 1;
    const opened = {
      sheet: readConsent(doc) !== null,
      libraries: [...libraries],
      exercises: exercises(),
      offer: offer(ctx),
    };
    await ctx.click(ctx.ui.transportBtn);
    const started = {
      sheets: doc.querySelectorAll('.va-consent').length,
      clients: ctx.clients.length,
    };
    ctx.client.cb.onStarted({});
    await drain();
    await ctx.sing([200, 200, 200]);
    ctx.clock.now += 5000;
    await ctx.click(ctx.ui.transportBtn);
    ctx.client.cb.onStopped('job-1');
    await drain();
    await ctx.click(ctx.ui.saveBtn);
    const saveAsked = { sheets: doc.querySelectorAll('.va-consent').length, ...saved(ctx) };
    await ctx.click(consentButton(doc, 'Not now'));
    const declined = {
      sheet: readConsent(doc) !== null,
      libraries: [...libraries],
      exercises: exercises(),
      ...saved(ctx),
    };
    await ctx.click(ctx.ui.saveBtn);
    await ctx.click(consentButton(doc, 'Download and continue'));
    runtime.downloads[0].finish();
    await drain();
    const agreed = {
      libraries: [...libraries],
      exercises: exercises(),
      offer: offer(ctx),
      ...saved(ctx),
    };
    return { opened, started, saveAsked, declined, agreed };
  },

  // The same device without a take: the picker's button asks for the download. A failed size read
  // says why in the caption; Not now keeps the offer with its button focused; after the download
  // the list loads and today's session entry takes the button's place and focus.
  async picker_offers_the_analyzer_download() {
    const libraries = [];
    const runtime = absentRuntime();
    const ctx = await bootWithSavedRecording(runtime, libraries);
    await drain();
    const readSize = runtime.device.runtimeDownloadSize;
    let first = true;
    runtime.device.runtimeDownloadSize = async () => {
      if (first) {
        first = false;
        throw new ctx.window.Error('Download size unavailable');
      }
      return readSize();
    };
    const doc = ctx.window.document;
    const focused = (button) => doc.activeElement === button;
    const offered = offer(ctx);
    await ctx.click(ctx.ui.analyzerBtn);
    await drain();
    const failed = {
      sheet: readConsent(doc) !== null,
      offer: offer(ctx),
      focused: focused(ctx.ui.analyzerBtn),
    };
    await ctx.click(ctx.ui.analyzerBtn);
    await drain();
    const asked = { title: readConsent(doc)?.title ?? null, offer: offer(ctx) };
    await ctx.click(consentButton(doc, 'Not now'));
    await drain();
    const declined = {
      sheet: readConsent(doc) !== null,
      offer: offer(ctx),
      focused: focused(ctx.ui.analyzerBtn),
      libraries: [...libraries],
    };
    await ctx.click(ctx.ui.analyzerBtn);
    await drain();
    await ctx.click(consentButton(doc, 'Download and continue'));
    await drain();
    const downloading = { notices: downloadNotices(doc).length, libraries: [...libraries] };
    runtime.downloads[0].finish();
    await drain();
    const agreed = {
      offer: offer(ctx),
      libraries: [...libraries],
      exercises: ctx.ui.exerciseSelect.options.length - 1,
      entry: ctx.ui.sessionEntryBtn.hidden ? null : text(ctx.ui.sessionEntryBtn),
      focused: focused(ctx.ui.sessionEntryBtn),
      downloads: runtime.downloads.length,
    };
    return { offered, failed, asked, declined, downloading, agreed };
  },
};
