import { withoutAudioExtension } from "./application/upload-formats";

// mm:ss ("3:29"). Negative durations clamp to 0 (an unclamped copy once
// rendered "-1:59"); null/NaN return null so each surface picks its own
// placeholder ("—" in a row, omitted in the rail).
export function clock(seconds: number | null | undefined) {
  if (seconds == null || isNaN(seconds)) return null;
  var s = Math.max(0, Math.round(seconds));
  return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0");
}

// A span of two clock times, "3:47–3:52", or the one time when both read the same ("0:09"):
// a phrase inside one second.
export function clockSpan(start: number, end: number, joiner = "–", format: (seconds: number) => string | null = clock) {
  const from = format(start), to = format(end);
  return from === to ? String(from) : from + joiner + to;
}

export const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

// "Jun 7", month first (DESIGN-VOICE.md §7), with the year when it differs from today's ("Jun 7, 2025").
export function dateLabel(timestamp: string | number | Date | null | undefined) {
  if (!timestamp) return null;
  var d = new Date(timestamp);
  if (isNaN(d.getTime())) return null;
  var label = MONTHS[d.getMonth()] + " " + d.getDate();
  return d.getFullYear() === new Date().getFullYear() ? label : label + ", " + d.getFullYear();
}

// "7:42 pm": the time of day, shown beside a date that another recording shares.
export function timeLabel(timestamp: string | number | Date | null | undefined) {
  if (!timestamp) return null;
  var d = new Date(timestamp);
  if (isNaN(d.getTime())) return null;
  var hours = d.getHours();
  return (hours % 12 || 12) + ":" + String(d.getMinutes()).padStart(2, "0") + (hours < 12 ? " am" : " pm");
}

// "Jun 7, 7:42 pm": a date and its time of day together, as the benchmark dashboard lists runs.
export function dateTimeLabel(timestamp: string | number | Date | null | undefined) {
  var date = dateLabel(timestamp);
  return date === null ? null : date + ", " + timeLabel(timestamp);
}

const PRACTICE_PREFIX = "Practice — ";

/** Exercise titles before they moved to sentence case, as older takes and labels store them. */
const TITLE_CASE_EXERCISES: Record<string, string> = {
  "Constant Pitch": "Constant pitch", "Pitch Glide": "Pitch glide", "Pitch Stair": "Pitch stair",
  "Intonation Arc": "Intonation arc", "Resonance Target": "Resonance target",
};

/**
 * An exercise as a recording is named after it. Older takes carry older titles: "Warmup — straw hum"
 * from before the titles used a comma reads "Warmup, straw hum", and "Pitch Glide" from before they
 * moved to sentence case reads "Pitch glide".
 */
export function exerciseName(title: string | null | undefined) {
  var name = (title || "free practice").replace(/ — /g, ", ");
  name = TITLE_CASE_EXERCISES[name] ?? name;
  return name.charAt(0).toUpperCase() + name.slice(1);
}

/**
 * A recording's name on every surface: a practice take's exercise ("Free practice", also for
 * labels stored as "Practice — free practice"), an upload's file name without its extension, and
 * "Live take" for a saved live-microphone take, whose file is always "realtime-session.wav".
 * An upload's label is its file name, so any name loses an audio extension. The date and length
 * go beside the name (recordingWhen).
 */
export function displayName(session: { label?: string | null; filename?: string | null; id?: string } | null | undefined) {
  var raw = (session && (session.label || session.filename || session.id)) || "";
  if (raw === "realtime-session.wav") return "Live take";
  if (raw.startsWith(PRACTICE_PREFIX)) return exerciseName(raw.slice(PRACTICE_PREFIX.length));
  return withoutAudioExtension(raw);
}

/** The two pieces shown beside a recording's name: "Oct 28" (with the year when not this year) and "5:39". */
export function recordingWhen(item: { timestamp?: string | number | Date | null; duration_seconds?: number | null }) {
  return { date: dateLabel(item.timestamp), length: clock(item.duration_seconds) };
}

/** What tells two takes apart, older first: their dates, or their names when both fall on one day. */
export function pairLabels(older: {date: string | null; name: string}, newer: {date: string | null; name: string}) {
  return older.date && newer.date && older.date !== newer.date ? [older.date, newer.date] : [older.name, newer.name];
}

// "median 189 Hz" — one rounding rule (Math.round) everywhere; toFixed(0)
// on another surface could disagree by 1 Hz on the same recording.
export function medianHz(f0: number | null | undefined) {
  if (f0 == null || isNaN(f0)) return null;
  return "median " + Math.round(f0) + " Hz";
}
