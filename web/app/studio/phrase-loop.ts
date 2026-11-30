/*
 * Loop phrase (STUDIO.md, Reading item 4; RECORDINGS-COMPONENTS.md, Play bar): while it is on,
 * playback repeats the transcript row the timeline's Phrase shows (timeline-view.ts, shownRow) from
 * LOOP_LEAD before its first word to LOOP_TAIL after its last, until it is turned off. A seek moves
 * the loop to the row at the new time; new rows (an edit, another recording) move it to the row
 * under the playhead. playback.ts feeds it the audio's time and seeks.
 */
import type { TranscriptRow } from './transcript-rows-logic';
import { shownRow } from './timeline-view';

/** Seconds of the loop before the row's first word starts, so its onset is heard. */
const LOOP_LEAD = 0.1;
/** Seconds of the loop after the row's last word ends, so its release is heard. */
const LOOP_TAIL = 0.3;

interface LoopRange {
  start: number;
  end: number;
}

/** The span a loop of `row` plays in a recording `duration` s long. */
export function loopRange(row: Pick<TranscriptRow, 'start' | 'end'>, duration: number): LoopRange {
  return {
    start: Math.max(0, row.start - LOOP_LEAD),
    end: Math.min(duration, row.end + LOOP_TAIL),
  };
}

interface LoopAudio {
  readonly currentTime: number;
  readonly duration: number;
  seek(time: number): void;
}

export function phraseLoop(audio: LoopAudio, onChange: (on: boolean) => void) {
  let rows: readonly TranscriptRow[] = [];
  let range: LoopRange | null = null;

  function place(time: number) {
    const row = shownRow(rows, time);
    range = row ? loopRange(row, audio.duration) : null;
  }
  function set(on: boolean) {
    const was = range !== null;
    if (on === was) return;
    if (on) place(audio.currentTime);
    else range = null;
    if ((range !== null) !== was) onChange(range !== null);
  }

  return {
    get range(): LoopRange | null {
      return range;
    },
    /** Turns the loop on at the row under the playhead, which moves to its start when outside it, or off. */
    toggle() {
      set(range === null);
      if (range && (audio.currentTime < range.start || audio.currentTime > range.end))
        audio.seek(range.start);
    },
    off() {
      set(false);
    },
    /** The rows of the reading; a loop on moves to the row under the playhead, and goes off without rows. */
    setRows(next: readonly TranscriptRow[]) {
      rows = next;
      if (!range) return;
      if (rows.length) place(audio.currentTime);
      else set(false);
    },
    /** Before a seek the person made: the loop moves to the row at `time`. */
    seeking(time: number) {
      if (range) place(time);
    },
    /** At each time update: past the loop's end, seeks to its start and returns true. */
    tick(time: number): boolean {
      if (!range || time < range.end) return false;
      audio.seek(range.start);
      return true;
    },
    /** When the recording ends: with the loop on, seeks to its start and returns true, so playback restarts. */
    ended(): boolean {
      if (!range) return false;
      audio.seek(range.start);
      return true;
    },
  };
}
