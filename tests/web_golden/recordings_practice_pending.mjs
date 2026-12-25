// jsdom harness for a Practice take in Recordings while its analysis runs (LIBRARY.md): the take
// saved in Practice is a row with its phase and bar at once, and its panel shows the progress
// and the take's Practice numbers until the reading replaces it. Usage:
// node recordings_practice_pending.mjs [case...]; writes {case: observations} as JSON
// (tests/test_web/test_recordings_practice_pending_js.py).

import { exitOnUnhandledRejection } from './app-shell.mjs';
import { SAVED_REPORT, boot, drain, lastRecord, runCases, text } from './practice_flow_fixture.mjs';
import { summary } from './studio_app_fixture.mjs';

exitOnUnhandledRejection();

const progress = (phase, fraction) => ({
  type: 'progress',
  progress: {
    phase,
    fraction,
    message: phase === 'transcribing' ? 'Transcribing with Whisper...' : phase,
    filename: null,
  },
});

function row(doc, id) {
  const node = doc.querySelector(`#studio-library [data-job-id="${id}"]`);
  return (
    node && {
      state: node.getAttribute('data-row-state'),
      name: text(node.querySelector('.va-row__name')),
      caption: text(node.querySelector('.va-row__caption')),
      bar: text(node.querySelector('.va-row__pct')),
      opens: node.querySelector('.va-row__main').tagName === 'BUTTON',
    }
  );
}

const header = (doc) => {
  const back = doc.querySelector('.va-header__back');
  return back && !back.hidden ? back.textContent : null;
};
const openRow = (doc) =>
  [...doc.querySelectorAll('#studio-library .va-row__main[aria-current="page"]')].map(
    (main) =>
      main.closest('.va-row').getAttribute('data-job-id') ??
      main.closest('.va-row').getAttribute('data-session-id')
  );
const noticeText = (node) =>
  node && [
    [...node.classList].find((c) => c.startsWith('va-notice--')).slice('va-notice--'.length),
    text(node.querySelector('.va-notice__title')),
    text(node.querySelector('.va-notice__caption')),
    [...node.querySelectorAll('.va-notice__actions button')].map(text),
  ];
const practiceNotice = (ctx) => noticeText(ctx.ui.noticeSlot.querySelector('.va-notice'));
const failedRow = (doc, id) => {
  const node = doc.querySelector(`#studio-library [data-errored-id="${id}"]`);
  return (
    node && [text(node.querySelector('.va-row__name')), text(node.querySelector('.va-row__reason'))]
  );
};

function panel(doc) {
  const node = doc.querySelector('.va-pending');
  if (!node) return null;
  const bar = node.querySelector('.va-notice__bar');
  return {
    title: text(node.querySelector('.va-notice__title')),
    caption: text(node.querySelector('.va-notice__caption')),
    bar: bar ? Number(bar.getAttribute('aria-valuenow')) : null,
    cells: [...node.querySelectorAll('.va-stat')].map((cell) =>
      ['.va-stat__label', '.va-stat__value'].map((part) => text(cell.querySelector(part)))
    ),
    note: text(node.querySelector('.va-pending > .va-caption')),
  };
}

const CASES = {
  async saved_take_in_recordings() {
    const ctx = await boot();
    const doc = ctx.window.document;
    await ctx.takeToRecap({ jobId: 'job-7' });
    await ctx.click(ctx.ui.saveBtn);
    // Practice measured the take live; its record keeps the pitch and time in band.
    const record = {
      ...ctx.serverRecord(lastRecord(ctx)),
      median_pitch_hz: 198.4,
      percent_in_target: 43.6,
    };
    ctx.M.application.listPracticeRecords = () =>
      Promise.resolve({ items: [record], deleted_ids: [] });
    const sessions = [];
    ctx.M.application.getSession = (id) => {
      sessions.push(id);
      return Promise.resolve({ ...summary(id, '2026-01-15T12:00:00Z'), result: SAVED_REPORT });
    };
    await ctx.navigate('recordings');
    const watchers = ctx.watchers.filter((w) => w.jobId === 'job-7');
    const queued = row(doc, 'job-7');
    watchers[0].onEvent(progress('transcribing', 0.35));
    await drain();
    const transcribing = row(doc, 'job-7');
    const opened = new Promise((res) =>
      ctx.window.addEventListener('hashchange', res, { once: true })
    );
    doc.querySelector('#studio-library [data-job-id="job-7"] .va-row__main').click();
    await opened;
    await drain();
    const hash = ctx.window.location.hash;
    const pending = panel(doc);
    const back = header(doc);
    const marked = openRow(doc);
    watchers[0].onEvent(progress('analyzing', 0.7));
    await drain();
    const analyzing = panel(doc);
    // The progress event rebuilt the row (Queued -> Analyzing); it stays marked.
    const markedAfterProgress = openRow(doc);
    // The analysis finishes: the server lists the recording, and its reading opens.
    ctx.bodies.sessions.items = [
      { ...summary('job-7', '2026-01-15T12:00:00Z'), label: 'Free practice' },
    ];
    watchers[0].onEvent({ type: 'done', jobId: 'job-7' });
    await drain();
    return {
      streams: watchers.length,
      queued,
      transcribing,
      hash,
      pending,
      back,
      marked,
      analyzing,
      markedAfterProgress,
      afterDone: {
        panel: panel(doc),
        sessions,
        rowAsJob: row(doc, 'job-7'),
        readingShown: !doc.getElementById('main-content').classList.contains('hidden'),
        recordingRow: text(
          doc.querySelector('#studio-library [data-session-id="job-7"] .va-row__name')
        ),
      },
    };
  },

  // An exercise's time inside is measured against the exercise's own range.
  async exercise_take_panel() {
    const ctx = await boot();
    await ctx.takeToRecap({ jobId: 'job-9' });
    await ctx.click(ctx.ui.saveBtn);
    const record = {
      ...ctx.serverRecord(lastRecord(ctx)),
      exercise_id: 'phrase-read',
      median_pitch_hz: 198.4,
      percent_in_target: 43.6,
    };
    ctx.M.application.listPracticeRecords = () =>
      Promise.resolve({ items: [record], deleted_ids: [] });
    await ctx.navigate('recordings/job-9');
    return panel(ctx.window.document).cells;
  },

  // A take without a band (no time in band in its record) fails; its panel says so, offers Try
  // again, and the retry brings back the progress with the take still opening its panel.
  async failed_take_panel() {
    const ctx = await boot();
    const doc = ctx.window.document;
    await ctx.takeToRecap({ jobId: 'job-8' });
    await ctx.click(ctx.ui.saveBtn);
    const record = {
      ...ctx.serverRecord(lastRecord(ctx)),
      median_pitch_hz: 198.4,
      percent_in_target: null,
      duration_seconds: 20,
    };
    ctx.M.application.listPracticeRecords = () =>
      Promise.resolve({ items: [record], deleted_ids: [] });
    await ctx.navigate('recordings/job-8');
    const before = panel(doc);
    ctx.watchers[0].onEvent({
      type: 'error',
      error: { code: 'ENGINE_ERROR', message: 'Acoustic worker crashed.' },
    });
    await drain();
    const failedPanel = doc.querySelector('.va-pending');
    const failed = {
      notice: noticeText(failedPanel.querySelector('.va-notice')),
      ...panel(doc),
      back: header(doc),
      practiceTarget: null,
    };
    // Practice's notice opens the take's panel, not the latest recording.
    const toPanel = new Promise((res) =>
      ctx.window.addEventListener('hashchange', res, { once: true })
    );
    ctx.window.location.hash = 'practice';
    await toPanel;
    await drain();
    const practice = practiceNotice(ctx);
    const opened = new Promise((res) =>
      ctx.window.addEventListener('hashchange', res, { once: true })
    );
    [...ctx.ui.noticeSlot.querySelectorAll('button')]
      .find((b) => b.textContent === 'Open in Recordings')
      .click();
    await opened;
    await drain();
    failed.practiceTarget = ctx.window.location.hash;
    const reopened = noticeText(doc.querySelector('.va-pending .va-notice'));
    [...doc.querySelectorAll('.va-pending button')]
      .find((b) => b.textContent === 'Try again')
      .click();
    await drain();
    const retried = {
      submits: ctx.callsOf('submitHeldJob').map(([id]) => id),
      row: row(doc, 'job-8'),
      panel: panel(doc),
      streams: ctx.watchers.filter((w) => w.jobId === 'job-8').length,
    };
    // The header's Back is the way back to the list on a phone.
    doc.querySelector('.va-header__back').click();
    await drain();
    return { before, failed, practice, reopened, retried, afterBack: ctx.window.location.hash };
  },

  // A lost event stream asks the job's status before the row says anything: a job still running
  // is followed again, and one that finished is the recording, in Recordings and in Practice alike.
  async lost_stream_recovers() {
    const ctx = await boot();
    const doc = ctx.window.document;
    await ctx.takeToRecap({ jobId: 'job-9' });
    await ctx.click(ctx.ui.saveBtn);
    const statuses = [
      { id: 'job-9', status: 'transcribing', phase: 'transcribing' },
      { id: 'job-9', status: 'done' },
    ];
    ctx.M.application.getJob = () => Promise.resolve(statuses.shift());
    await ctx.navigate('recordings');
    const lost = { type: 'error', error: { code: 'CONNECTION_LOST', message: 'Lost connection' } };
    ctx.watchers[0].onEvent(lost);
    await drain();
    const recovered = {
      row: row(doc, 'job-9'),
      failed: failedRow(doc, 'job-9'),
      notice: practiceNotice(ctx),
      streams: ctx.watchers.length,
    };
    ctx.watchers[1].onEvent(lost);
    await drain();
    return {
      recovered,
      finished: {
        row: row(doc, 'job-9'),
        failed: failedRow(doc, 'job-9'),
        notice: practiceNotice(ctx),
      },
    };
  },

  // A status that cannot be read after a lost stream fails the row as a lost connection, and
  // Practice's notice says it could not check: the two agree.
  async lost_stream_unreadable() {
    const ctx = await boot();
    const doc = ctx.window.document;
    await ctx.takeToRecap({ jobId: 'job-10' });
    await ctx.click(ctx.ui.saveBtn);
    ctx.M.application.getJob = () => Promise.reject(new Error('network down'));
    await ctx.navigate('recordings');
    ctx.watchers[0].onEvent({
      type: 'error',
      error: { code: 'CONNECTION_LOST', message: 'Lost connection' },
    });
    await drain();
    return { failed: failedRow(doc, 'job-10'), notice: practiceNotice(ctx) };
  },
  // Leaving the panel closes it: a failure or a retry after that, or coming back to Recordings,
  // shows the library with the take's row, never the panel again.
  async left_panel_stays_closed() {
    const leave = async (jobId, before, after) => {
      const ctx = await boot();
      const doc = ctx.window.document;
      await ctx.takeToRecap({ jobId });
      await ctx.click(ctx.ui.saveBtn);
      const fail = async () => {
        ctx.watchers
          .filter((w) => w.jobId === jobId)
          .at(-1)
          .onEvent({
            type: 'error',
            error: { code: 'ENGINE_ERROR', message: 'Acoustic worker crashed.' },
          });
        await drain();
      };
      await ctx.navigate('recordings/' + jobId);
      if (before === 'fail') await fail();
      if (after === 'practice') {
        await ctx.navigate('practice');
        await ctx.navigate('recordings');
      } else {
        doc.querySelector('.va-header__back').click();
        await drain();
      }
      if (after === 'fail') await fail();
      if (after === 'retry') {
        doc.querySelector(`#studio-library [data-errored-id="${jobId}"] .va-row__retry`).click();
        await drain();
      }
      return {
        page: doc.getElementById('dashboard').dataset.studioPage,
        panel: doc.querySelector('#dashboard-main .va-pending') !== null,
        row: row(doc, jobId),
        failed: failedRow(doc, jobId),
      };
    };
    return {
      failsAfterBack: await leave('job-11', null, 'fail'),
      retriedAfterBack: await leave('job-12', 'fail', 'retry'),
      backFromPractice: await leave('job-13', null, 'practice'),
    };
  },
};

runCases(CASES);
