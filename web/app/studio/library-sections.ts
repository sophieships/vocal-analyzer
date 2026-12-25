import type { SessionSummary } from '../application/generated';
import { button } from '../components/button';
import type { FailedJob } from '../job-rows';
import {
  failedRow,
  jobRow,
  queueFailures,
  runningJobs,
  sessionRow,
  type RowContext,
} from '../list-rows';
import { el } from '../shared/dom-helpers';
import { uploadQueue } from '../upload-queue';
import { parseTimestamp } from './compare-logic';
import * as L from './studio-library-logic';

interface LibraryRows {
  sessions: SessionSummary[];
  errored: FailedJob[];
  practice: Record<string, boolean>;
  query: string;
  filter: L.LibraryFilter;
}

export function hasLibraryRows({ sessions, errored }: LibraryRows) {
  return (
    sessions.length > 0 ||
    errored.length > 0 ||
    runningJobs().length > 0 ||
    queueFailures(errored).length > 0
  );
}

interface ListItem {
  at: number | null;
  practice: boolean;
  name: { label?: string | null; filename?: string | null };
  node(): HTMLElement;
}

// Every row the list can show: the page's running uploads and its failures the server does not
// list yet (both newest, with no time), then the listed failures and recordings.
function items({ sessions, errored, practice }: LibraryRows, ctx: RowContext): ListItem[] {
  return [
    ...runningJobs().map(([id, entry]) => ({
      at: null,
      practice: !!entry.adopted,
      name: { filename: entry.filename },
      node: () => jobRow(id, entry, ctx),
    })),
    ...queueFailures(errored).map((failure) => ({
      at: null,
      practice: false,
      name: failure.job,
      node: () =>
        failedRow(
          failure.job,
          ctx,
          failure.hasJob ? undefined : () => uploadQueue.dismiss(failure.job.id)
        ),
    })),
    ...errored.map((job) => ({
      at: parseTimestamp(job),
      practice: false,
      name: job,
      node: () => failedRow(job, ctx),
    })),
    ...sessions.map((session) => ({
      at: parseTimestamp(session),
      practice: !!practice[session.id],
      name: session,
      node: () => sessionRow(session, ctx),
    })),
  ];
}

function weekSection(group: L.WeekGroup<ListItem>) {
  return el('section', {
    class: 'va-week',
    children: [
      el('h2', {
        class: 'va-week__heading',
        children: group.range
          ? [
              el('span', { text: group.name }),
              document.createTextNode(' '),
              el('span', { class: 'va-week__range', text: group.range }),
            ]
          : [el('span', { text: group.name })],
      }),
      el('div', {
        class: 'va-rows',
        attrs: { role: 'list' },
        children: group.items.map((item) => item.node()),
      }),
    ],
  });
}

export function librarySections(state: LibraryRows, ctx: RowContext) {
  const shown = items(state, ctx).filter(
    (item) =>
      L.passesFilter(item.practice, state.filter) &&
      L.matchesSearch(item.name, state.query, item.at)
  );
  return shown.length ? L.groupByWeek(shown, (item) => item.at, new Date()).map(weekSection) : [];
}

export function noMatchingRecordings(state: LibraryRows, clear: () => void) {
  const query = state.query.trim();
  return el('div', {
    class: 'va-library__none',
    attrs: { role: 'status' },
    children: query
      ? [
          el('p', { text: 'No recordings match “' + query + '”.' }),
          button({ label: 'Clear', kind: 'quiet', onPress: clear }),
        ]
      : [
          el('p', {
            text:
              state.filter === 'practice'
                ? 'No practice takes yet.'
                : 'No recordings outside Practice yet.',
          }),
        ],
  });
}
