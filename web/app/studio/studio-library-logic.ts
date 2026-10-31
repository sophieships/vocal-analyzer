/*
 * The Studio library's rules (STUDIO.md, Library): week groups, the filter, name search, the
 * "Latest:" link and the Compare pair. Pure functions of the listed items and the current time.
 */
import * as F from '../recordings-format';
import {parseTimestamp} from './compare-logic';

const MONTH_NAMES = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];

export type LibraryFilter = 'all' | 'recordings' | 'practice';
export interface WeekGroup<T> { key: string; name: string; range: string; items: T[] }
interface Named { label?: string | null; filename?: string | null; id?: string }
interface Dated extends Named { id: string; timestamp: string }

/** Local midnight of the Monday that starts `date`'s ISO week. */
function weekStart(date: Date) {
  const start = new Date(date.getFullYear(), date.getMonth(), date.getDate());
  start.setDate(start.getDate() - (start.getDay() + 6) % 7);
  return start;
}

function addDays(date: Date, days: number) {
  const next = new Date(date);
  next.setDate(next.getDate() + days);
  return next;
}

/** "12–18 Oct", or "27 Oct–2 Nov" when the week crosses a month. */
function weekRange(start: Date) {
  const end = addDays(start, 6);
  const endText = end.getDate() + ' ' + F.MONTHS[end.getMonth()];
  if (start.getMonth() === end.getMonth()) return start.getDate() + '–' + endText;
  return start.getDate() + ' ' + F.MONTHS[start.getMonth()] + '–' + endText;
}

/**
 * Items newest first under "This week", "Last week" (ISO weeks, Monday first), then one
 * "Earlier" group per month, named with its year when that is not this year. An item with no
 * time (an upload still running) or a time after this week leads This week.
 */
export function groupByWeek<T>(items: T[], timeOf: (item: T) => number | null, now: Date): Array<WeekGroup<T>> {
  const thisWeek = weekStart(now);
  const lastWeek = addDays(thisWeek, -7);
  const timed = items.map(item => ({ item, at: timeOf(item) }));
  // Untimed items (uploads in flight) lead, in the order given; the rest run newest first.
  const rank = (at: number | null) => (at === null || isNaN(at) ? Infinity : at);
  timed.sort((a, b) => (rank(a.at) === rank(b.at) ? 0 : rank(b.at) > rank(a.at) ? 1 : -1));
  const groups: Array<WeekGroup<T>> = [];
  for (const { item, at } of timed) {
    let key, name, range;
    if (at === null || isNaN(at) || at >= thisWeek.getTime()) {
      key = 'this-week'; name = 'This week'; range = weekRange(thisWeek);
    } else if (at >= lastWeek.getTime()) {
      key = 'last-week'; name = 'Last week'; range = weekRange(lastWeek);
    } else {
      const date = new Date(at);
      key = 'month-' + date.getFullYear() + '-' + date.getMonth();
      name = 'Earlier';
      range = MONTH_NAMES[date.getMonth()] + (date.getFullYear() === now.getFullYear() ? '' : ' ' + date.getFullYear());
    }
    const last = groups[groups.length - 1];
    if (last && last.key === key) last.items.push(item);
    else groups.push({ key, name, range, items: [item] });
  }
  return groups;
}

/** True when the search text is empty or is part of the item's label, filename or shown name, ignoring case. */
export function matchesSearch(item: Named, query: string) {
  const words = query.trim().toLowerCase();
  if (!words) return true;
  return [item.label, item.filename, F.displayName(item)].some(text => !!text && text.toLowerCase().includes(words));
}

/** True when an item of that kind shows under the filter. Uploads and failures count as recordings. */
export function passesFilter(isPractice: boolean, filter: LibraryFilter) {
  return filter === 'all' || (filter === 'practice') === isPractice;
}

/** "15 Oct, 0:24", with ", practice take" for a take saved from Practice and ", older analysis, can't be shown" for an entry whose analysis an older version saved. */
export function rowCaption(item: { timestamp?: string; duration_seconds?: number | null; has_analysis?: boolean }, isPractice: boolean) {
  const when = F.recordingWhen(item);
  return [when.date, when.length, isPractice ? 'practice take' : null,
    item.has_analysis === false ? 'older analysis, can\'t be shown' : null]
    .filter(Boolean).join(', ');
}

/** The newest recording's link, "Latest: Harbour reading, 15 Oct", or null with none. */
export function latestLink(sessions: Dated[]) {
  let newest: Dated | null = null;
  for (const session of sessions) {
    if (!newest || (parseTimestamp(session) ?? 0) > (parseTimestamp(newest) ?? 0)) newest = session;
  }
  if (!newest) return null;
  const when = F.dateLabel(newest.timestamp);
  return { href: '#recordings/' + newest.id, text: 'Latest: ' + F.displayName(newest) + (when ? ', ' + when : '') };
}

/** The two picked recordings, older first, and the footer's words; null until two are picked. */
export function comparePair(picks: string[], sessions: Dated[]) {
  const picked = picks.map(id => sessions.find(s => s.id === id)).filter((s): s is Dated => !!s);
  if (picked.length !== 2) return null;
  picked.sort((a, b) => (parseTimestamp(a) ?? 0) - (parseTimestamp(b) ?? 0));
  const [older, newer] = picked;
  const [a, b] = F.pairLabels({date: F.dateLabel(older.timestamp), name: F.displayName(older)},
    {date: F.dateLabel(newer.timestamp), name: F.displayName(newer)});
  return { aId: older.id, bId: newer.id, text: 'Compare ' + a + ' and ' + b };
}

