// Practice reminders as a downloadable calendar event (issue #403). The user's
// calendar app holds and fires the reminder, so neither build needs a push
// server, notification permission or a service-worker change.

export type ReminderFrequency = 'daily' | 'weekly';

export interface ReminderOptions {
  frequency: ReminderFrequency;
  /** Local wall-clock time, "HH:MM" as an <input type="time"> reports it. */
  time: string;
  /** 0 = Sunday … 6 = Saturday; used only for weekly reminders. */
  weekday: number;
  /** IANA time zone the event repeats in, such as "Europe/London". */
  timeZone: string;
  now: Date;
  uid: string;
  /** Address the event links to, the Practice surface of this build. */
  url: string;
}

const REMINDER_SUMMARY = 'A few minutes of voice practice';
const REMINDER_DESCRIPTION =
  'Open Practice when you are ready. Skipping a day is fine; nothing is counted.';

const ICS_DAYS = ['SU', 'MO', 'TU', 'WE', 'TH', 'FR', 'SA'];
const MINUTE = 60_000;
const DAY = 86_400_000;

interface Civil {
  year: number;
  month: number;
  day: number;
  hour: number;
  minute: number;
}

function pad(value: number, width = 2) {
  return String(value).padStart(width, '0');
}

const formatters = new Map<string, Intl.DateTimeFormat>();

function zonedCivil(timeZone: string, ms: number): Civil {
  let formatter = formatters.get(timeZone);
  if (!formatter) {
    formatter = new Intl.DateTimeFormat('en-US', {
      timeZone,
      hourCycle: 'h23',
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    });
    formatters.set(timeZone, formatter);
  }
  const parts = formatter.formatToParts(new Date(ms));
  const part = (type: string) => Number(parts.find((p) => p.type === type)!.value);
  return {
    year: part('year'),
    month: part('month'),
    day: part('day'),
    hour: part('hour'),
    minute: part('minute'),
  };
}

/** UTC offset of `timeZone` at instant `ms`, in whole minutes east of UTC. */
function offsetMinutes(timeZone: string, ms: number) {
  const c = zonedCivil(timeZone, ms);
  const local = Date.UTC(c.year, c.month - 1, c.day, c.hour, c.minute);
  return Math.round((local - Math.floor(ms / MINUTE) * MINUTE) / MINUTE);
}

/**
 * The instant a local wall-clock time denotes (RFC 5545 §3.3.5): the earlier one when the
 * time occurs twice, and the offset from before the change when the time is skipped.
 */
function instantOf(timeZone: string, c: Civil) {
  const local = Date.UTC(c.year, c.month - 1, c.day, c.hour, c.minute);
  // Every offset in effect within two days either side; UTC offsets span -12:00 to +14:00.
  const offsets = new Set<number>();
  for (let hours = -48; hours <= 48; hours += 3)
    offsets.add(offsetMinutes(timeZone, local + hours * 3_600_000));
  const valid = [...offsets]
    .map((offset) => local - offset * MINUTE)
    .filter((ms) => Math.round((local - ms) / MINUTE) === offsetMinutes(timeZone, ms));
  // A skipped time reads with the offset from before the clocks went forward, the smaller one.
  return valid.length ? Math.min(...valid) : local - Math.min(...offsets) * MINUTE;
}

function formatOffset(minutes: number) {
  const abs = Math.abs(minutes);
  return (minutes < 0 ? '-' : '+') + pad(Math.floor(abs / 60)) + pad(abs % 60);
}

function formatCivil(c: Civil) {
  return `${pad(c.year, 4)}${pad(c.month)}${pad(c.day)}T${pad(c.hour)}${pad(c.minute)}00`;
}

function civilFromUtcFields(ms: number): Civil {
  const d = new Date(ms);
  return {
    year: d.getUTCFullYear(),
    month: d.getUTCMonth() + 1,
    day: d.getUTCDate(),
    hour: d.getUTCHours(),
    minute: d.getUTCMinutes(),
  };
}

function parseTime(time: string) {
  const match = /^([01]\d|2[0-3]):([0-5]\d)$/.exec(time);
  if (!match) throw new RangeError(`Reminder time must be HH:MM, got "${time}".`);
  return { hour: Number(match[1]), minute: Number(match[2]) };
}

/** The first time the reminder falls on, at or after now. */
function firstOccurrence(options: ReminderOptions, hour: number, minute: number): Civil {
  const today = zonedCivil(options.timeZone, options.now.getTime());
  const todayMs = Date.UTC(today.year, today.month - 1, today.day);
  const step = options.frequency === 'daily' ? 1 : 7;
  let ahead =
    options.frequency === 'daily' ? 0 : (options.weekday - new Date(todayMs).getUTCDay() + 7) % 7;
  for (;;) {
    const candidate = { ...civilFromUtcFields(todayMs + ahead * DAY), hour, minute };
    if (instantOf(options.timeZone, candidate) >= options.now.getTime()) return candidate;
    ahead += step;
  }
}

interface OffsetChange {
  kind: 'DAYLIGHT' | 'STANDARD';
  wall: Civil;
  from: number;
  to: number;
}

function offsetChanges(timeZone: string, year: number): OffsetChange[] {
  const start = Date.UTC(year, 0, 1);
  const end = Date.UTC(year + 1, 0, 1);
  const changes: OffsetChange[] = [];
  let previous = offsetMinutes(timeZone, start);
  for (let ms = start + DAY; ms <= end; ms += DAY) {
    const current = offsetMinutes(timeZone, ms);
    if (current === previous) continue;
    let lo = ms - DAY;
    let hi = ms;
    while (hi - lo > MINUTE) {
      const mid = lo + Math.floor((hi - lo) / 2 / MINUTE) * MINUTE;
      if (offsetMinutes(timeZone, mid) === previous) lo = mid;
      else hi = mid;
    }
    if (hi >= end) break;
    changes.push({
      kind: current > previous ? 'DAYLIGHT' : 'STANDARD',
      wall: civilFromUtcFields(hi + previous * MINUTE),
      from: previous,
      to: current,
    });
    previous = current;
  }
  return changes;
}

/** The change as a yearly rule, such as "last Sunday of March at 01:00". */
function yearlyRule(change: OffsetChange) {
  const { year, month, day, hour, minute } = change.wall;
  const daysInMonth = new Date(Date.UTC(year, month, 0)).getUTCDate();
  const nth = day + 7 > daysInMonth ? -1 : Math.ceil(day / 7);
  const weekday = new Date(Date.UTC(year, month - 1, day)).getUTCDay();
  return {
    rrule: `RRULE:FREQ=YEARLY;BYMONTH=${month};BYDAY=${nth}${ICS_DAYS[weekday]}`,
    key: `${change.kind} ${change.from} ${change.to} ${month} ${nth}${weekday} ${hour}:${minute}`,
  };
}

function observance(change: OffsetChange, rrule?: string) {
  return [
    `BEGIN:${change.kind}`,
    `DTSTART:${formatCivil(change.wall)}`,
    `TZOFFSETFROM:${formatOffset(change.from)}`,
    `TZOFFSETTO:${formatOffset(change.to)}`,
    ...(rrule ? [rrule] : []),
    `END:${change.kind}`,
  ];
}

// Weekdays fall on the same dates every 28 years, so a rule that holds that long holds for
// as long as the zone keeps its current law.
const COVERED_YEARS = 28;

/**
 * VTIMEZONE lines for `timeZone` from the browser's time-zone data. Daylight saving that
 * follows the same nth-weekday rules for COVERED_YEARS years becomes yearly rules; other
 * changes are listed one by one for COVERED_YEARS years, and `until` then ends the event's
 * recurrence where that list ends. A zone without changes gets one fixed STANDARD block.
 */
function timeZoneLines(timeZone: string, year: number): { lines: string[]; until: string | null } {
  const lines = ['BEGIN:VTIMEZONE', `TZID:${timeZone}`];
  const years = Array.from({ length: COVERED_YEARS }, (_, i) => offsetChanges(timeZone, year + i));
  const rules = years[0].map(yearlyRule);
  const repeats =
    rules.length === 2 &&
    years.every((changes) => {
      const later = changes.map(yearlyRule);
      return later.length === 2 && later.every((rule, i) => rule.key === rules[i].key);
    });
  if (repeats) {
    years[0].forEach((change, i) => lines.push(...observance(change, rules[i].rrule)));
    lines.push('END:VTIMEZONE');
    return { lines, until: null };
  }
  const listed = years.flat();
  const initial = offsetMinutes(timeZone, Date.UTC(year, 0, 1));
  const fixed: OffsetChange = {
    kind: 'STANDARD',
    wall: { year: 1970, month: 1, day: 1, hour: 0, minute: 0 },
    from: initial,
    to: initial,
  };
  lines.push(...observance(fixed));
  listed.forEach((change) => lines.push(...observance(change)));
  lines.push('END:VTIMEZONE');
  return { lines, until: listed.length ? `${year + COVERED_YEARS - 1}1231T235959Z` : null };
}

function escapeText(text: string) {
  return text
    .replace(/\\/g, '\\\\')
    .replace(/;/g, '\\;')
    .replace(/,/g, '\\,')
    .replace(/\r?\n/g, '\\n');
}

/** Folds one content line at 75 octets (RFC 5545 §3.1) without splitting a UTF-8 character. */
export function foldLine(line: string): string {
  const encoder = new TextEncoder();
  const out: string[] = [];
  let current = '';
  let octets = 0;
  for (const char of line) {
    const size = encoder.encode(char).length;
    // Continuation lines start with a space, which counts toward their 75 octets.
    const limit = out.length === 0 ? 75 : 74;
    if (octets + size > limit) {
      out.push(current);
      current = '';
      octets = 0;
    }
    current += char;
    octets += size;
  }
  out.push(current);
  return out.join('\r\n ');
}

export function practiceReminderIcs(options: ReminderOptions): string {
  const { hour, minute } = parseTime(options.time);
  const first = firstOccurrence(options, hour, minute);
  const zone = timeZoneLines(options.timeZone, first.year);
  const rule =
    (options.frequency === 'daily'
      ? 'RRULE:FREQ=DAILY'
      : `RRULE:FREQ=WEEKLY;BYDAY=${ICS_DAYS[options.weekday]}`) +
    (zone.until ? `;UNTIL=${zone.until}` : '');
  const lines = [
    'BEGIN:VCALENDAR',
    'VERSION:2.0',
    'PRODID:-//vocal-analyzer//Practice reminder//EN',
    'CALSCALE:GREGORIAN',
    ...zone.lines,
    'BEGIN:VEVENT',
    `UID:${options.uid}`,
    `DTSTAMP:${formatCivil(civilFromUtcFields(options.now.getTime()))}Z`,
    `DTSTART;TZID=${options.timeZone}:${formatCivil(first)}`,
    'DURATION:PT15M',
    rule,
    `SUMMARY:${escapeText(REMINDER_SUMMARY)}`,
    `DESCRIPTION:${escapeText(REMINDER_DESCRIPTION)}`,
    `URL:${options.url}`,
    'TRANSP:TRANSPARENT',
    'BEGIN:VALARM',
    'ACTION:DISPLAY',
    `DESCRIPTION:${escapeText(REMINDER_SUMMARY)}`,
    'TRIGGER:PT0M',
    'END:VALARM',
    'END:VEVENT',
    'END:VCALENDAR',
  ];
  return lines.map(foldLine).join('\r\n') + '\r\n';
}
