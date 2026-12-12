// Exercise-picker consent cases for a browser with saved recordings and no analyzer.
import { IDBFactory } from 'fake-indexeddb';
import {
  GUIDED_EXERCISES,
  SAVED_REPORT,
  profileCore,
  boot,
  drain,
  saved,
  text,
} from './practice_flow_fixture.mjs';
import {
  absentRuntime,
  consentButton,
  downloadNotices,
  readConsent,
} from './runtime_consent_fixture.mjs';

// A device whose store holds one saved recording and has no runtime. Each exercise list built
// from the recordings pushes the number of reports it read to `libraries`.
export function bootWithSavedRecording(runtime, libraries, exercises = () => GUIDED_EXERCISES) {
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
        core: profileCore,
        store,
        identity: { id: 'absent-runtime', version: '1' },
        runtime: { analyze: unused, presentReport: unused, cancel() {}, dispose() {} },
        exercises: async (reports) => {
          libraries.push(reports.length);
          return exercises();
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

export const EXERCISE_CONSENT_CASES = {
  async installed_analyzer_with_failed_exercises_can_retry() {
    const libraries = [];
    const runtime = absentRuntime();
    const ctx = await bootWithSavedRecording(runtime, libraries, () => {
      if (libraries.length === 1) throw new Error('Exercises unavailable');
      return GUIDED_EXERCISES;
    });
    const doc = ctx.window.document;
    await drain();
    await ctx.click(ctx.ui.analyzerBtn);
    await ctx.click(consentButton(doc, 'Download and continue'));
    runtime.downloads[0].finish();
    await drain();
    const retry = [...ctx.ui.exercisePicker.querySelectorAll('button')].find(
      (button) => !button.hidden && text(button) === 'Try again'
    );
    const failed = {
      status: text(ctx.ui.analyzerCaption),
      downloadOffered: !ctx.ui.analyzerBtn.hidden,
      retryOffered: !!retry,
    };
    if (retry) await ctx.click(retry);
    return {
      failed,
      attempts: libraries.length,
      downloads: runtime.downloads.length,
      sheet: readConsent(doc) !== null,
      session: ctx.ui.sessionEntryBtn.hidden ? null : text(ctx.ui.sessionEntryBtn),
    };
  },

  async picker_completion_keeps_focus_elsewhere() {
    const runtime = absentRuntime();
    const ctx = await bootWithSavedRecording(runtime, []);
    const doc = ctx.window.document;
    await drain();
    ctx.ui.analyzerBtn.focus();
    await ctx.click(ctx.ui.analyzerBtn);
    await ctx.click(consentButton(doc, 'Download and continue'));
    ctx.ui.transportBtn.focus();
    runtime.downloads[0].finish();
    await drain();
    return {
      focusKept: doc.activeElement === ctx.ui.transportBtn,
      session: ctx.ui.sessionEntryBtn.hidden ? null : text(ctx.ui.sessionEntryBtn),
    };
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
  // is announced in the caption; Not now keeps the offer with its button focused; after the download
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
    const announcement =
      [...ctx.ui.exercisePicker.querySelectorAll('[role="status"]')]
        .map(text)
        .find((message) => message.includes('download size')) ?? null;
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
    return { offered, failed, announcement, asked, declined, downloading, agreed };
  },
};
