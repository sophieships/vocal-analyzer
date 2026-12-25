/*
 * Progress (docs/design/redesign/PROGRESS.md): the trend of every analyzed recording and practice
 * day, full width, with its Metric and Range controls and the "Hear <first> against <latest>"
 * link. It loads the session list, the practice records and the similarity trajectory when its
 * route opens; a revisit keeps the chart on screen and repaints only when the data changed.
 */
import { application } from './application/bootstrap';
import type { Contracts } from './application/contracts';
import { emptyState } from './components/empty-state';
import { notice } from './components/notice';
import { placeSheetNotice } from './components/sheet';
import { skeleton } from './components/skeleton';
import { pendingDeletes } from './pending-deletes';
import { prefs as P, resonanceUnit } from './prefs';
import { trendSection, type TrendRange } from './progress/trend';
import type { PracticeRecord } from './progress/trend-math';
import { el } from './shared/dom-helpers';
import { listSavedSessions } from './studio/library-data';
import { focusRenderedRoute, parseRoute } from './studio/routes';
import { uploadQueue } from './upload-queue';

type Session = Contracts['SessionList']['items'][number];

const view = document.getElementById('progress-view')!;
const main = el('main', { class: 'va-progress' });
const title = el('h1', {
  class: 'va-progress__title',
  text: 'Progress',
  attrs: { tabindex: '-1' },
});
let loadError: HTMLElement | null = null;
const summaries = el('aside', {
  class: 'va-progress',
  attrs: { 'aria-label': 'Practice and speech details', hidden: '' },
});
view.append(main, summaries);

const state = {
  // The first load settled (well or not); until then the page is a skeleton.
  ready: false,
  // The last session-list load, or the preferences read, failed: a notice with Try again.
  failed: false,
  sessions: [] as Session[],
  targets: {} as NonNullable<Contracts['SessionList']['targets']>,
  nearMargins: {} as NonNullable<Contracts['SessionList']['near_margins']>,
  practiceRecords: [] as PracticeRecord[],
  similarity: null as Contracts['SimilarityTrajectory'] | null,
  field: 'f0',
  range: 'all' as TrendRange,
  // Bumped by every load, so an older response never overwrites a newer one.
  epoch: 0,
  // What the last paint drew, so a revisit repaints only when something changed.
  painted: '',
};

function signature() {
  return JSON.stringify([
    state.ready,
    state.failed,
    state.sessions,
    state.targets,
    state.nearMargins,
    state.practiceRecords,
    state.similarity,
    state.field,
    state.range,
    resonanceUnit(P.get()),
  ]);
}

// Draws the page again, keeping focus on the control that had it, or on the title once that control
// is gone (Try again after a load that worked).
function render() {
  const sig = signature();
  if (sig === state.painted) return;
  state.painted = sig;
  loadError?.remove();
  loadError = null;
  const body: Element[] = [];
  summaries.replaceChildren();
  if (!state.ready) {
    body.push(skeleton({ shapes: ['chart'], label: 'Loading your progress' }));
  } else {
    if (state.failed) {
      loadError = notice({
        kind: 'error',
        title: "Your progress didn't load",
        caption: 'Your recordings are still saved.',
        actions: [
          {
            label: 'Try again',
            kind: 'secondary',
            onPress: () => {
              void load();
            },
          },
        ],
      });
      body.push(loadError);
    }
    const trend = trendSection({
      sessions: state.sessions,
      practiceRecords: state.practiceRecords,
      targets: state.targets,
      nearMargins: state.nearMargins,
      resonanceUnit: resonanceUnit(P.get()),
      similarity: state.similarity,
      field: state.field,
      range: state.range,
      now: Date.now(),
      onField(field) {
        state.field = field;
        render();
      },
      onRange(range) {
        state.range = range;
        render();
      },
    });
    if (trend) {
      body.push(trend.chart);
      summaries.append(...trend.summaries.map((text) => el('p', { class: 'va-caption', text })));
    } else if (!state.failed) {
      body.push(
        emptyState({
          title: 'Your trend starts with your first recording',
          body: 'Every analyzed recording and practice day is plotted here, so you can see how your voice moves over weeks.',
          action: {
            label: 'Open Practice',
            onPress: () => {
              window.location.hash = 'practice';
            },
          },
        })
      );
    }
  }
  const active = document.activeElement;
  const focused = main.contains(active) ? active! : null;
  main.replaceChildren(title, ...body);
  if (focused) {
    const again = [...main.querySelectorAll<HTMLElement>(focused.localName)].find(
      (node) => node.textContent === focused.textContent
    );
    (again ?? title).focus({ preventScroll: true });
  }
  summaries.hidden = !summaries.childElementCount;
  if (loadError) placeSheetNotice(loadError);
}

async function load() {
  const epoch = ++state.epoch;
  const [prefsRead, sessions, practice, similarity] = await Promise.allSettled([
    P.load(),
    listSavedSessions(),
    application.listPracticeRecords(),
    application.similarityTrajectory(),
  ]);
  if (epoch !== state.epoch) return;
  if (sessions.status === 'fulfilled') {
    state.sessions = (sessions.value.items || []).filter(
      (s) => !pendingDeletes.isPending('session:' + s.id)
    );
    state.targets = sessions.value.targets || {};
    state.nearMargins = sessions.value.near_margins || {};
  } else {
    console.warn('Progress: failed to load sessions', sessions.reason);
  }
  if (practice.status === 'fulfilled') {
    state.practiceRecords = (practice.value.items || []).filter(
      (r) => !pendingDeletes.isPending('practice:' + r.id)
    );
  } else {
    console.warn('Progress: failed to load practice records', practice.reason);
  }
  if (similarity.status === 'fulfilled') state.similarity = similarity.value;
  else console.warn('Progress: failed to load the similarity trajectory', similarity.reason);
  if (prefsRead.status === 'rejected')
    console.warn('Progress: failed to load preferences', prefsRead.reason);
  state.failed = sessions.status === 'rejected' || prefsRead.status === 'rejected';
  state.ready = true;
  render();
  focusRenderedRoute('progress');
}

function isActive() {
  return parseRoute().route === 'progress';
}

function activate() {
  render();
  void load();
}

window.addEventListener('hashchange', () => {
  if (isActive()) activate();
});
queueMicrotask(() => {
  if (isActive()) activate();
});
// A changed unit or band repaints the chart; a finished analysis adds its recording.
P.subscribe(() => {
  if (isActive() && state.ready) render();
});
uploadQueue.subscribe((event) => {
  if (event.type === 'done' && isActive()) void load();
});

// The surface harness (tests/web_golden/surface_render.mjs) opens and reloads the page through this.
export const progress = { activate, reload: load };
