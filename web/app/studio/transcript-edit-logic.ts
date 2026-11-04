import type { TypedWord } from '../application/operations';
import type { TimedWord } from './transcript-rows-logic';

/*
 * Editing the reading's words (TRANSCRIPT-EDITING.md): a row's box holds its words as
 * one line, Done sends the whole transcript with the row's words replaced, and "Show original"
 * and "Was:" read Whisper's words in the row's time span.
 */

interface Span { start: number; end: number }

/** The words typed into a row's box, split at whitespace. */
export function typedWords(text: string): string[] {
  return text.split(/\s+/).filter(Boolean);
}

/** Words as the line a row's box holds. */
export function lineOf(words: ReadonlyArray<{ text: string }>): string {
  return words.map(word => word.text).join(' ');
}

/**
 * The whole transcript as the PUT body: every row's words in order, the words typed into row
 * `index` in place of its own, each word carrying the span of its row. The server reads the span
 * only for words that replace none of Whisper's, such as words typed into a "No words" row.
 */
export function transcriptBody(rows: ReadonlyArray<Span & { words: ReadonlyArray<{ text: string }> }>, index: number, text: string): TypedWord[] {
  return rows.flatMap((row, i) => (i === index ? typedWords(text) : row.words.map(word => word.text))
    .map(word => ({ text: word, start: row.start, end: row.end })));
}

/**
 * Each row's reach for Whisper's words: from the middle of the gap before it to the middle of the
 * gap after it, so a word deleted at a row's edge, or a whole row deleted, still reads as a row's.
 */
export function rowReaches(rows: readonly Span[]): Span[] {
  return rows.map((row, i) => ({
    start: i ? (rows[i - 1].end + row.start) / 2 : -Infinity,
    end: i < rows.length - 1 ? (row.end + rows[i + 1].start) / 2 : Infinity,
  }));
}

/** Whisper's words in a row's reach: the ones whose middle falls inside it. */
export function originalWords(whisper: readonly TimedWord[], row: Span): TimedWord[] {
  return whisper.filter(word => {
    const middle = (word.start + word.end) / 2;
    return middle >= row.start && middle <= row.end;
  });
}

/** True when the person's words differ from Whisper's: a word changed or added, or one deleted. */
export function hasEdit(edited: { words: ReadonlyArray<{ changed: boolean }>; whisper_words: readonly unknown[] } | null | undefined): boolean {
  if (!edited) return false;
  return edited.words.length !== edited.whisper_words.length || edited.words.some(word => word.changed);
}
