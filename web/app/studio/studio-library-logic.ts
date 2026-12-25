/*
 * The Recordings library's rules (LIBRARY.md): week groups, the filter, the search, the
 * row captions, the latest recording, the Compare pair and the delete prompt's words. Pure
 * functions of the listed items and the current time.
 */
import * as F from '../recordings-format';
import { parseTimestamp } from './compare-logic';

const MONTH_NAMES = [
  'January',
  'February',
  'March',
  'April',
  'May',
  'June',
  'July',
  'August',
  'September',
  'October',
  'November',
  'December',
];

export type LibraryFilter = 'all' | 'recordings' | 'practice';
export interface WeekGroup<T> {
  key: string;
  name: string;
  range: string;
  items: T[];
}
interface Named {
  label?: string | null;
  filename?: string | null;
  id?: string;
}
interface Dated extends Named {
  id: string;
  timestamp: string;
}

/** Local midnight of the Monday that starts `date`'s ISO week. */
function weekStart(date: Date) {
  const start = new Date(date.getFullYear(), date.getMonth(), date.getDate());
  start.setDate(start.getDate() - ((start.getDay() + 6) % 7));
  return start;
}

function addDays(date: Date, days: number) {
  const next = new Date(date);
  next.setDate(next.getDate() + days);
  return next;
}

/** "Oct 12–18", or "Oct 27–Nov 2" when the week crosses a month. */
function weekRange(start: Date) {
  const end = addDays(start, 6);
  const startText = F.MONTHS[start.getMonth()] + ' ' + start.getDate();
  if (start.getMonth() === end.getMonth()) return startText + '–' + end.getDate();
  return startText + '–' + F.MONTHS[end.getMonth()] + ' ' + end.getDate();
}

/**
 * Items newest first under "This week", "Last week" (ISO weeks, Monday first), then one group
 * per month named by the month alone ("July"), with its year when that is not this year. An item
 * with no time (an upload still running) or a time after this week leads This week.
 */
export function groupByWeek<T>(
  items: T[],
  timeOf: (item: T) => number | null,
  now: Date
): Array<WeekGroup<T>> {
  const thisWeek = weekStart(now);
  const lastWeek = addDays(thisWeek, -7);
  const timed = items.map((item) => ({ item, at: timeOf(item) }));
  // Untimed items (uploads in flight) lead, in the order given; the rest run newest first.
  const rank = (at: number | null) => (at === null || isNaN(at) ? Infinity : at);
  timed.sort((a, b) => (rank(a.at) === rank(b.at) ? 0 : rank(b.at) > rank(a.at) ? 1 : -1));
  const groups: Array<WeekGroup<T>> = [];
  for (const { item, at } of timed) {
    let key, name, range;
    if (at === null || isNaN(at) || at >= thisWeek.getTime()) {
      key = 'this-week';
      name = 'This week';
      range = weekRange(thisWeek);
    } else if (at >= lastWeek.getTime()) {
      key = 'last-week';
      name = 'Last week';
      range = weekRange(lastWeek);
    } else {
      const date = new Date(at);
      key = 'month-' + date.getFullYear() + '-' + date.getMonth();
      name =
        MONTH_NAMES[date.getMonth()] +
        (date.getFullYear() === now.getFullYear() ? '' : ' ' + date.getFullYear());
      range = '';
    }
    const last = groups[groups.length - 1];
    if (last && last.key === key) last.items.push(item);
    else groups.push({ key, name, range, items: [item] });
  }
  return groups;
}

/** The time a row adds to its date when another recording shares the day ("Jul 17, 7:42 pm"). */
const ROW_TIME = /,?\s+\d{1,2}:\d{2}\s*[ap]m\b.*$/;

/**
 * True when every word is part of the date a row shows: a month from its third letter on ("mar",
 * "March"), a day beside a month ("Mar 14") or a year ("December 2025"). Fewer letters or a day
 * alone would add rows from most months to a search for a name.
 */
function matchesDate(at: number, words: string[]) {
  const date = new Date(at);
  const month = MONTH_NAMES[date.getMonth()].toLowerCase();
  const isMonth = (word: string) => word.length >= 3 && month.startsWith(word);
  const hasMonth = words.some(isMonth);
  const isYear = (word: string) => word === String(date.getFullYear());
  const isDay = (word: string) => hasMonth && word === String(date.getDate());
  return words.length > 0 && words.every((word) => isMonth(word) || isYear(word) || isDay(word));
}

/**
 * True when the search text is empty, is part of the item's label, filename or shown name, or reads
 * as the date of `at`, the item's time, ignoring case.
 */
export function matchesSearch(item: Named, query: string, at: number | null = null) {
  const text = query.trim().toLowerCase();
  if (!text) return true;
  return (
    [item.label, item.filename, F.displayName(item)].some((name) =>
      name?.toLowerCase().includes(text)
    ) ||
    (at !== null &&
      matchesDate(
        at,
        text
          .replace(ROW_TIME, '')
          .split(/[\s,.]+/)
          .filter(Boolean)
      ))
  );
}

/** True when an item of that kind shows under the filter. Uploads and failures count as recordings. */
export function passesFilter(isPractice: boolean, filter: LibraryFilter) {
  return filter === 'all' || (filter === 'practice') === isPractice;
}

/** The ids of recordings that share their day with another, whose captions carry the time of day. */
export function sharedDays(items: Array<{ id: string; timestamp?: string | null }>) {
  const byDay: Record<string, string[]> = {};
  for (const item of items) {
    const at = parseTimestamp(item);
    if (at === null) continue;
    const day = new Date(at);
    const key = [day.getFullYear(), day.getMonth(), day.getDate()].join('-');
    (byDay[key] ??= []).push(item.id);
  }
  return new Set(
    Object.values(byDay)
      .filter((ids) => ids.length > 1)
      .flat()
  );
}

/** The caption's pieces: "Jul 17", "7:42 pm" when `withTime`, and "4:11". */
export function captionPieces(
  item: { timestamp?: string; duration_seconds?: number | null },
  withTime: boolean
) {
  const when = F.recordingWhen(item);
  return [when.date, withTime ? F.timeLabel(item.timestamp) : null, when.length].filter(
    (piece): piece is string => !!piece
  );
}

/** The newest recording's id, or null with none. */
export function latestId(sessions: Dated[]) {
  let newest: Dated | null = null;
  for (const session of sessions) {
    if (!newest || (parseTimestamp(session) ?? 0) > (parseTimestamp(newest) ?? 0)) newest = session;
  }
  return newest ? newest.id : null;
}

/** The two selected recordings, older first; null unless exactly two are selected. */
export function comparePair(selected: string[], sessions: Dated[]) {
  const picked = selected
    .map((id) => sessions.find((s) => s.id === id))
    .filter((s): s is Dated => !!s);
  if (picked.length !== 2) return null;
  picked.sort((a, b) => (parseTimestamp(a) ?? 0) - (parseTimestamp(b) ?? 0));
  return { aId: picked[0].id, bId: picked[1].id };
}

const COUNT_WORDS = [
  '',
  'One',
  'Two',
  'Three',
  'Four',
  'Five',
  'Six',
  'Seven',
  'Eight',
  'Nine',
  'Ten',
  'Eleven',
  'Twelve',
];

/** What a delete prompt names: a recording with its caption pieces, or a failed analysis; a Practice take's record goes too. */
export interface Deletable {
  name: string;
  pieces: string[];
  timestamp?: string | null;
  failed?: boolean;
  practice?: boolean;
  reference?: boolean;
}

/** "from July" when every recording falls in one month (with the year outside this one), else "from Jul 3 to Oct 28". */
function spanOf(items: Deletable[], now: Date) {
  const times = items
    .map(parseTimestamp)
    .filter((at): at is number => at !== null)
    .sort((a, b) => a - b);
  if (!times.length) return null;
  const first = new Date(times[0]);
  const last = new Date(times[times.length - 1]);
  if (first.getMonth() === last.getMonth() && first.getFullYear() === last.getFullYear()) {
    return (
      MONTH_NAMES[first.getMonth()] +
      (first.getFullYear() === now.getFullYear() ? '' : ' ' + first.getFullYear())
    );
  }
  return F.dateLabel(first) + ' to ' + F.dateLabel(last);
}

/**
 * The delete prompt (RECORDINGS-COMPONENTS.md, Confirm delete): "Delete this recording?" naming it
 * with its caption, or "Delete 7 recordings?" with their count in words and the months they span.
 * Practice takes add that their practice records go too.
 */
export function deletePrompt(items: Deletable[], now = new Date()) {
  const takes = items.filter((item) => item.practice).length;
  const warning = items.some((item) => item.reference)
    ? ' This also clears the reference for each goal that uses ' +
      (items.length === 1 ? 'this recording.' : 'one of these recordings.')
    : '';
  if (items.length === 1) {
    const [item] = items;
    const body = item.failed
      ? item.name + '. Its file and its failed analysis are deleted.'
      : [item.name, ...item.pieces].join(', ') + '. Its audio and its reading are deleted.';
    return {
      title: 'Delete this recording?',
      body:
        body + (takes ? ' Its practice record goes too.' : '') + warning + " This can't be undone.",
    };
  }
  const span = spanOf(items, now);
  const count = (n: number) => COUNT_WORDS[n] ?? String(n);
  const records =
    takes === items.length
      ? ' Their practice records go too.'
      : takes === 1
        ? ' One is a Practice take; its practice record goes too.'
        : takes
          ? ' ' + count(takes) + ' are Practice takes; their practice records go too.'
          : '';
  return {
    title: 'Delete ' + items.length + ' recordings?',
    body:
      count(items.length) +
      ' recordings' +
      (span ? ' from ' + span : '') +
      '. Their audio and their readings are deleted.' +
      records +
      warning +
      " This can't be undone.",
  };
}
