// Practice reminders as a downloadable calendar event (issue #403). The user's
// calendar app holds and fires the reminder, so neither build needs a push
// server, notification permission or a service-worker change.

export type ReminderFrequency = "daily" | "weekly";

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

export const REMINDER_SUMMARY = "A few minutes of voice practice";
export const REMINDER_DESCRIPTION =
  "An invitation to practise, if today suits you. Open Practice when you are ready; "
  + "skipping a day is fine, and nothing is counted.";

const ICS_DAYS = ["SU", "MO", "TU", "WE", "TH", "FR", "SA"];
const MINUTE = 60_000;
const DAY = 86_400_000;

interface Civil { year: number; month: number; day: number; hour: number; minute: number }

function pad(value: number, width = 2) {
  return String(value).padStart(width, "0");
}

function zonedCivil(timeZone: string, ms: number): Civil {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit",
  }).formatToParts(new Date(ms));
  const part = (type: string) => Number(parts.find(p => p.type === type)!.value);
  return { year: part("year"), month: part("month"), day: part("day"), hour: part("hour"), minute: part("minute") };
}

/** UTC offset of `timeZone` at instant `ms`, in whole minutes east of UTC. */
function offsetMinutes(timeZone: string, ms: number) {
  const c = zonedCivil(timeZone, ms);
  const local = Date.UTC(c.year, c.month - 1, c.day, c.hour, c.minute);
  return Math.round((local - Math.floor(ms / MINUTE) * MINUTE) / MINUTE);
}

function formatOffset(minutes: number) {
  const abs = Math.abs(minutes);
  return (minutes < 0 ? "-" : "+") + pad(Math.floor(abs / 60)) + pad(abs % 60);
}

function formatCivil(c: Civil) {
  return `${pad(c.year, 4)}${pad(c.month)}${pad(c.day)}T${pad(c.hour)}${pad(c.minute)}00`;
}

function civilFromUtcFields(ms: number): Civil {
  const d = new Date(ms);
  return { year: d.getUTCFullYear(), month: d.getUTCMonth() + 1, day: d.getUTCDate(),
    hour: d.getUTCHours(), minute: d.getUTCMinutes() };
}

function parseTime(time: string) {
  const match = /^([01]\d|2[0-3]):([0-5]\d)$/.exec(time);
  if (!match) throw new RangeError(`Reminder time must be HH:MM, got "${time}".`);
  return { hour: Number(match[1]), minute: Number(match[2]) };
}

/** The first date, on or after now in `timeZone`, the reminder falls on at the chosen time. */
function firstOccurrence(options: ReminderOptions, hour: number, minute: number): Civil {
  const today = zonedCivil(options.timeZone, options.now.getTime());
  const todayMs = Date.UTC(today.year, today.month - 1, today.day);
  const passed = today.hour * 60 + today.minute >= hour * 60 + minute;
  let ahead: number;
  if (options.frequency === "daily") {
    ahead = passed ? 1 : 0;
  } else {
    ahead = (options.weekday - new Date(todayMs).getUTCDay() + 7) % 7;
    if (ahead === 0 && passed) ahead = 7;
  }
  const date = civilFromUtcFields(todayMs + ahead * DAY);
  return { ...date, hour, minute };
}

/**
 * VTIMEZONE lines for `timeZone`, derived from the offset changes in `year`.
 * Two changes a year (ordinary daylight saving) become yearly rules such as
 * "last Sunday of March"; a zone without changes gets one fixed STANDARD block.
 */
function timeZoneLines(timeZone: string, year: number): string[] {
  const start = Date.UTC(year, 0, 1);
  const end = Date.UTC(year + 1, 0, 1);
  const changes: { at: number; from: number; to: number }[] = [];
  let previous = offsetMinutes(timeZone, start);
  for (let ms = start + DAY; ms <= end; ms += DAY) {
    const current = offsetMinutes(timeZone, ms);
    if (current === previous) continue;
    let lo = ms - DAY;
    let hi = ms;
    while (hi - lo > MINUTE) {
      const mid = lo + Math.floor((hi - lo) / 2 / MINUTE) * MINUTE;
      if (offsetMinutes(timeZone, mid) === previous) lo = mid; else hi = mid;
    }
    changes.push({ at: hi, from: previous, to: current });
    previous = current;
  }

  const lines = ["BEGIN:VTIMEZONE", `TZID:${timeZone}`];
  if (changes.length === 0) {
    const offset = formatOffset(previous);
    return [...lines, "BEGIN:STANDARD", "DTSTART:19700101T000000", `TZOFFSETFROM:${offset}`,
      `TZOFFSETTO:${offset}`, "END:STANDARD", "END:VTIMEZONE"];
  }
  for (const change of changes) {
    const kind = change.to > change.from ? "DAYLIGHT" : "STANDARD";
    const wall = civilFromUtcFields(change.at + change.from * MINUTE);
    lines.push(`BEGIN:${kind}`, `DTSTART:${formatCivil(wall)}`,
      `TZOFFSETFROM:${formatOffset(change.from)}`, `TZOFFSETTO:${formatOffset(change.to)}`);
    if (changes.length === 2) {
      const daysInMonth = new Date(Date.UTC(wall.year, wall.month, 0)).getUTCDate();
      const nth = wall.day + 7 > daysInMonth ? -1 : Math.ceil(wall.day / 7);
      const weekday = new Date(Date.UTC(wall.year, wall.month - 1, wall.day)).getUTCDay();
      lines.push(`RRULE:FREQ=YEARLY;BYMONTH=${wall.month};BYDAY=${nth}${ICS_DAYS[weekday]}`);
    }
    lines.push(`END:${kind}`);
  }
  lines.push("END:VTIMEZONE");
  return lines;
}

function escapeText(text: string) {
  return text.replace(/\\/g, "\\\\").replace(/;/g, "\\;").replace(/,/g, "\\,").replace(/\r?\n/g, "\\n");
}

/** Folds one content line at 75 octets (RFC 5545 §3.1) without splitting a UTF-8 character. */
export function foldLine(line: string): string {
  const encoder = new TextEncoder();
  const out: string[] = [];
  let current = "";
  let octets = 0;
  for (const char of line) {
    const size = encoder.encode(char).length;
    // Continuation lines start with a space, which counts toward their 75 octets.
    const limit = out.length === 0 ? 75 : 74;
    if (octets + size > limit) {
      out.push(current);
      current = "";
      octets = 0;
    }
    current += char;
    octets += size;
  }
  out.push(current);
  return out.join("\r\n ");
}

export function practiceReminderIcs(options: ReminderOptions): string {
  const { hour, minute } = parseTime(options.time);
  const first = firstOccurrence(options, hour, minute);
  const rule = options.frequency === "daily"
    ? "RRULE:FREQ=DAILY"
    : `RRULE:FREQ=WEEKLY;BYDAY=${ICS_DAYS[options.weekday]}`;
  const lines = [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//vocal-analyzer//Practice reminder//EN",
    "CALSCALE:GREGORIAN",
    "METHOD:PUBLISH",
    ...timeZoneLines(options.timeZone, first.year),
    "BEGIN:VEVENT",
    `UID:${options.uid}`,
    `DTSTAMP:${formatCivil(civilFromUtcFields(options.now.getTime()))}Z`,
    `DTSTART;TZID=${options.timeZone}:${formatCivil(first)}`,
    "DURATION:PT15M",
    rule,
    `SUMMARY:${escapeText(REMINDER_SUMMARY)}`,
    `DESCRIPTION:${escapeText(REMINDER_DESCRIPTION)}`,
    `URL:${options.url}`,
    "TRANSP:TRANSPARENT",
    "BEGIN:VALARM",
    "ACTION:DISPLAY",
    `DESCRIPTION:${escapeText(REMINDER_SUMMARY)}`,
    "TRIGGER:PT0M",
    "END:VALARM",
    "END:VEVENT",
    "END:VCALENDAR",
  ];
  return lines.map(foldLine).join("\r\n") + "\r\n";
}
