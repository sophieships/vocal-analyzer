import type { TypedWord } from '../application/operations';
import type { TimedWord } from './transcript-rows-logic';

/*
 * Editing the reading's words (TRANSCRIPT-EDITING.md): a row being corrected holds its words as
 * one line, saving sends the whole transcript with the corrected rows' words in place of their
 * own, and "Whisper heard" and "Show Whisper's words" read Whisper's words in each row's reach.
 */

interface Span {
  start: number;
  end: number;
}
interface Edit {
  words: ReadonlyArray<{ changed: boolean }>;
  whisper_words: readonly unknown[];
}

/** The words typed into a row's box, split at whitespace. */
export function typedWords(text: string): string[] {
  return text.split(/\s+/).filter(Boolean);
}

/** Words as the line a row being corrected holds: a word that joins the word before it follows it with no space. */
export function lineOf(words: ReadonlyArray<{ text: string; joins_previous?: boolean }>): string {
  return words.map((word, i) => (i && !word.joins_previous ? ' ' : '') + word.text).join('');
}

/**
 * The whole transcript as the PUT body: every row's words in order as its line reads them, the
 * words typed into a row of `typed` (by its index) in place of its own, each word carrying the span
 * of its row. The server reads the span only for words that replace none of Whisper's, such as
 * words typed into a "No words" row.
 */
export function transcriptBody(
  rows: ReadonlyArray<Span & { words: ReadonlyArray<{ text: string; joins_previous?: boolean }> }>,
  typed: ReadonlyMap<number, string>
): TypedWord[] {
  return rows.flatMap((row, i) =>
    typedWords(typed.get(i) ?? lineOf(row.words)).map((word) => ({
      text: word,
      start: row.start,
      end: row.end,
    }))
  );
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
  return whisper.filter((word) => {
    const middle = (word.start + word.end) / 2;
    return middle >= row.start && middle <= row.end;
  });
}

// A word as Whisper's and the person's words both hold it: its text and its times.
const wordKey = (word: TimedWord) =>
  String(word.text).trim() + '\u0000' + word.start + '\u0000' + word.end;

/**
 * The person's words as the rows read them: each word they left as Whisper wrote it carries
 * Whisper's probability for it, found by its text and times, which such a word keeps.
 */
export function editedWords(edited: {
  words: readonly TimedWord[];
  whisper_words: readonly TimedWord[];
}): TimedWord[] {
  const heard = new Map(edited.whisper_words.map((word) => [wordKey(word), word.probability]));
  return edited.words.map((word) => {
    const probability = word.changed ? undefined : heard.get(wordKey(word));
    return probability === undefined ? word : { ...word, probability };
  });
}

/** True when the person's words differ from Whisper's: a word changed or added, or one deleted. */
export function hasEdit(edited: Edit | null | undefined): boolean {
  if (!edited) return false;
  return (
    edited.words.length !== edited.whisper_words.length || edited.words.some((word) => word.changed)
  );
}

/**
 * True when the saved words differ from the ones the shown analysis used: changed since a
 * re-analysis with the person's words, or, before one, different from Whisper's.
 */
export function analysisStale(
  edited: (Edit & { edited_at: string; consumed_by: { at: string } | null }) | null | undefined
): boolean {
  if (!edited) return false;
  return edited.consumed_by
    ? Date.parse(edited.edited_at) > Date.parse(edited.consumed_by.at)
    : hasEdit(edited);
}
