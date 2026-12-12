import type {
  FeedbackInterval,
  SegmentSequenceView,
  TakeContextView,
} from '../application/generated';
import { accumulateExerciseScore, type Score } from '../practice-logic';
import * as SP from '../session-plan-logic';

export const STANDARD_PASSAGE_ID = 'standard-passage';
export const CUSTOM_PASSAGE_ID = 'custom-passage';

export interface CaptureFrame {
  timestamp_s: number;
  duration_s: number;
}
export interface SegmentOptions {
  duration_s?: number;
  /** Stage-resolved mode; the host already forces carryover stages to blind. */
  savedMode?: FeedbackInterval['mode'];
  now?: () => Date;
  /** Share across machines selected during one visit. */
  cursors?: Map<string, number>;
  trackInlineText?: boolean;
}

export function createSegmentMachine(sequence: SegmentSequenceView, options: SegmentOptions = {}) {
  const cursors = options.cursors ?? new Map<string, number>();
  const count = sequence.segments.length;
  if (!count) throw new Error('segments must not be empty');
  if (sequence.segments.some((segment) => segment.advance === 'loop') && !(options.duration_s! > 0))
    throw new Error('loop requires duration_s');
  const boundedIndex = (value: number) =>
    sequence.end === 'wrap'
      ? ((value % count) + count) % count
      : Math.max(0, Math.min(count - 1, value));
  function startIndex() {
    const date = (options.now ?? (() => new Date()))();
    const day = Date.UTC(date.getFullYear(), date.getMonth(), date.getDate()) / 86400000;
    return sequence.start === 'daily' ? ((day % count) + count) % count : 0;
  }
  let index = boundedIndex(cursors.get(sequence.id) ?? startIndex());
  cursors.set(sequence.id, index);
  const snapshot = (row: FeedbackInterval): FeedbackInterval => ({ ...row });
  let rows: FeedbackInterval[] = [];
  let segments: Omit<FeedbackInterval, 'mode'>[] = [];
  let preferences: { at: number; mode: FeedbackInterval['mode'] }[] = [];
  let frames: { frame: CaptureFrame; accepted: boolean }[] = [];
  let visitStart = 0;
  let taking = false;
  let complete = false;
  let savedMode = options.savedMode ?? 'guide';
  let pass = 0;
  let run = 0;
  let acceptedEnd: number | undefined;
  let excluded = 0;
  const seconds = new Map<string, number>();
  const current = () => sequence.segments[index];
  let textIds: string[] = [];
  function recordText() {
    const segment = current();
    if (segment.shows_supplied_text || (options.trackInlineText && segment.text))
      textIds.push(segment.id);
  }
  function mode(segmentId: string, saved: FeedbackInterval['mode']) {
    const segment = sequence.segments.find((segment) => segment.id === segmentId)!;
    const forced =
      segment.feedback === 'hidden' ? 'blind' : segment.feedback === 'shown' ? 'guide' : null;
    return SP.resolveFeedbackMode(saved, null, forced);
  }
  const active = () => rows.at(-1);
  function clearRun() {
    run = 0;
    acceptedEnd = undefined;
  }
  function close(at: number) {
    const row = segments.at(-1);
    if (row && row.end_s === null) row.end_s = at;
  }
  function open(at: number) {
    segments.push({ sequence_id: sequence.id, segment_id: current().id, start_s: at, end_s: null });
  }
  function move(step: number, at: number) {
    if (taking && complete) return false;
    const next = boundedIndex(index + step);
    if (next === index) return false;
    index = next;
    cursors.set(sequence.id, index);
    if (taking) {
      recordText();
      // Boundaries only move forward: a stamp behind the last one would rewrite history.
      at = Math.max(at, visitStart);
      let position = Math.max(
        0,
        segments.findIndex((row) => row.start_s <= at && (row.end_s === null || at < row.end_s))
      );
      const row = segments[position];
      if (at > row.start_s) {
        segments.splice(++position, 0, { ...row, start_s: at });
        row.end_s = at;
      }
      for (const interval of segments.slice(position)) interval.segment_id = current().id;
    }
    visitStart = at;
    clearRun();
    reconcile();
    return true;
  }
  function attribute(frame: CaptureFrame) {
    const end = frame.timestamp_s + frame.duration_s;
    const row = rows.find(
      (row) =>
        frame.timestamp_s >= row.start_s - 1e-9 && (row.end_s === null || end <= row.end_s + 1e-9)
    );
    return row ? snapshot(row) : null;
  }
  function credit(frame: CaptureFrame, accepted: boolean) {
    const interval = attribute(frame);
    const end = frame.timestamp_s + frame.duration_s;
    if (
      !interval &&
      rows.some(
        (row) =>
          row.end_s !== null && frame.timestamp_s < row.end_s - 1e-9 && end > row.end_s + 1e-9
      )
    )
      excluded++;
    if (accepted && interval)
      seconds.set(interval.segment_id, (seconds.get(interval.segment_id) ?? 0) + frame.duration_s);
    return interval;
  }
  function reconcile() {
    rows = [];
    for (const segment of segments) {
      let start = segment.start_s;
      let saved = preferences[0].mode;
      const append = (end: number | null) => {
        const resolved = mode(segment.segment_id, saved);
        const previous = active();
        if (
          previous &&
          previous.sequence_id === segment.sequence_id &&
          previous.segment_id === segment.segment_id &&
          previous.mode === resolved &&
          previous.end_s === start
        )
          previous.end_s = end;
        else rows.push({ ...segment, start_s: start, end_s: end, mode: resolved });
      };
      for (const preference of preferences) {
        if (segment.end_s !== null && preference.at >= segment.end_s) break;
        if (preference.at > start) {
          append(preference.at);
          start = preference.at;
        }
        saved = preference.mode;
      }
      append(segment.end_s);
    }
    seconds.clear();
    excluded = 0;
    for (const entry of frames) credit(entry.frame, entry.accepted);
  }
  return {
    current,
    visitStart: () => visitStart,
    textIds: () => (textIds.length ? [...textIds] : null),
    intervals: () => rows.map(snapshot),
    excludedFrames: () => excluded,
    acceptedSeconds: (segmentId: string) => seconds.get(segmentId) ?? 0,
    steadySeconds: () => run,
    outcome: (): TakeContextView['sequence_outcome'] =>
      sequence.end === 'finish' ? (complete ? 'complete' : 'incomplete') : null,
    next: (at: number) => move(1, at),
    previous: (at: number) => move(-1, at),
    startTake(at = 0) {
      textIds = [];
      recordText();
      segments = [];
      preferences = [{ at, mode: savedMode }];
      frames = [];
      pass = 0;
      complete = false;
      taking = true;
      visitStart = at;
      clearRun();
      open(at);
      reconcile();
    },
    /** Settles the take. The host calls it from the transport's `stopped` event, after every frame
     *  of the take has been delivered: frames delivered later are still credited to the closed
     *  intervals but no longer advance `steady` or `loop`. A sequence keeps its cursor for the visit. */
    onTakeEnd(at: number, reachedStop: boolean) {
      if (!taking) return;
      close(at);
      taking = false;
      reconcile();
      if (current().advance === 'take' && reachedStop) move(1, at);
    },
    finish(at: number) {
      if (!taking || sequence.end !== 'finish' || complete) return;
      close(at);
      complete = true;
      reconcile();
    },
    /** Accepts the stage-resolved mode; the host already forces carryover stages to blind. */
    setFeedback(feedbackMode: FeedbackInterval['mode'], at: number) {
      savedMode = feedbackMode;
      if (!taking || complete) return;
      preferences.push({ at, mode: savedMode });
      reconcile();
    },
    attribute,
    onFrame(frame: CaptureFrame, score: Score | null, gatedVoiced: boolean) {
      const end = frame.timestamp_s + frame.duration_s;
      const row = active();
      if (taking && !complete && row && frame.timestamp_s >= visitStart) {
        const nextPass = options.duration_s
          ? Math.floor(frame.timestamp_s / options.duration_s)
          : 0;
        if (nextPass > pass) {
          pass = nextPass;
          if (current().advance === 'loop' && pass * options.duration_s! >= visitStart)
            move(1, pass * options.duration_s!);
        }
      }
      const accepted = accumulateExerciseScore({ scored: 0, within: 0 }, score, gatedVoiced);
      frames.push({ frame: { ...frame }, accepted });
      const interval = credit(frame, accepted);
      if (
        !taking ||
        complete ||
        !interval ||
        frame.timestamp_s < visitStart - 1e-9 ||
        current().advance !== 'steady'
      )
        return;
      if (
        acceptedEnd !== undefined &&
        (accepted ? frame.timestamp_s : end) - acceptedEnd > 0.5 + 1e-9
      )
        run = 0;
      if (!accepted) return;
      acceptedEnd = end;
      run = score!.within_target ? run + frame.duration_s : 0;
      if (run + 1e-9 >= 2) move(1, end);
    },
  };
}
