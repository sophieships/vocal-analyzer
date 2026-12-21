import { ApplicationError, type Contracts } from '../application/contracts';
import { reportWords } from '../application/report-words';
import { roundLikePython } from '../application/round';
import type { TranscriptEditInput } from './scheduler';

type Edit = Contracts['EditedTranscript'];
type Whisper = Edit['whisper_words'][number];
type Typed = TranscriptEditInput['words'][number];
type Span = { start: number; end: number };
type Written = Span & { text: string; parts: Whisper[] };
type Match = { i: number; j: number; length: number };

function invalid(message: string): never {
  throw new ApplicationError('validation_failed', message, 422);
}

function hinted(word: Typed): word is Typed & Span {
  return word.start != null && word.end != null;
}

function writtenWords(words: Whisper[]): Written[] {
  const written: Written[] = [];
  for (const word of words) {
    const last = written.at(-1);
    const text = word.text.trim();
    if (word.joins_previous && last) {
      last.parts.push(word);
      last.text += text;
      last.end = word.end;
    } else written.push({ text, start: word.start, end: word.end, parts: [word] });
  }
  return written;
}

// When all words carry hints, repeated phrases match only within their own row.
function diffKeys(written: Written[], typed: Typed[]): [string[], string[]] {
  if (!typed.length || !typed.every(hinted))
    return [written.map((w) => w.text), typed.map((w) => w.text)];
  const key = (span: Span) => span.start + ',' + span.end;
  const rows = [...new Map(typed.map((w) => [key(w), w])).values()].sort(
    (a, b) => a.start - b.start || a.end - b.end
  );
  const indices = new Map(rows.map((w, i) => [key(w), i]));
  const bounds = rows.slice(1).map((row, i) => (rows[i].end + row.start) / 2);
  const original = written.map((word) => {
    const middle = (word.start + word.end) / 2;
    let low = 0,
      high = bounds.length;
    while (low < high) {
      const mid = (low + high) >>> 1;
      if (bounds[mid] < middle) low = mid + 1;
      else high = mid;
    }
    return low + ':' + word.text;
  });
  return [original, typed.map((w) => indices.get(key(w)) + ':' + w.text)];
}

// difflib.SequenceMatcher(autojunk=False): split around the longest contiguous
// match, breaking ties by earliest original position, then earliest typed position.
function matches(a: string[], b: string[]): Match[] {
  const positions = new Map<string, number[]>();
  b.forEach((text, j) => {
    const row = positions.get(text);
    if (row) row.push(j);
    else positions.set(text, [j]);
  });
  const pending = [[0, a.length, 0, b.length]];
  const blocks: Match[] = [];
  while (pending.length) {
    const [a0, a1, b0, b1] = pending.pop()!;
    let prior = new Map<number, number>();
    let best: Match = { i: a0, j: b0, length: 0 };
    for (let i = a0; i < a1; i++) {
      const next = new Map<number, number>();
      for (const j of positions.get(a[i]) ?? []) {
        if (j < b0) continue;
        if (j >= b1) break;
        const length = (prior.get(j - 1) ?? 0) + 1;
        next.set(j, length);
        if (length > best.length) best = { i: i - length + 1, j: j - length + 1, length };
      }
      prior = next;
    }
    const { i, j, length } = best;
    if (!length) continue;
    blocks.push(best);
    if (a0 < i && b0 < j) pending.push([a0, i, b0, j]);
    if (i + length < a1 && j + length < b1) pending.push([i + length, a1, j + length, b1]);
  }
  blocks.sort((a, b) => a.i - b.i);
  blocks.push({ i: a.length, j: b.length, length: 0 });
  return blocks;
}

function spread(output: Edit['words'], run: Typed[], start: number, end: number) {
  const sizes = run.map((w) => Array.from(w.text).length);
  const total = sizes.reduce((sum, n) => sum + n, 0);
  let done = 0,
    left = start;
  for (const [i, word] of run.entries()) {
    done += sizes[i];
    const right =
      done === total
        ? end
        : Math.min(
            end,
            Math.max(start, roundLikePython(start + ((end - start) * done) / total, 3))
          );
    output.push({ text: word.text, start: left, end: right, changed: true });
    left = right;
  }
}

function insert(output: Edit['words'], run: Typed[], before?: Written, after?: Written) {
  const low = before?.end ?? -Infinity,
    high = after?.start ?? Infinity;
  let hint = run.find(hinted);
  if (!hint) {
    const point = before?.end ?? after?.start ?? 0;
    spread(output, run, point, point);
    return;
  }
  let from = 0;
  for (let i = 0; i <= run.length; i++) {
    const word = run[i];
    if (word && (!hinted(word) || (hint.start === word.start && hint.end === word.end))) continue;
    const start = Math.min(Math.max(hint.start, low), high);
    spread(output, run.slice(from, i), start, Math.min(Math.max(hint.end, start), high));
    if (word && hinted(word)) hint = word;
    from = i;
  }
}

/** Browser counterpart of models.edited_transcript.apply_transcript_edit. */
export function applyTranscriptEdit({ previous, result, words }: TranscriptEditInput): Edit {
  const whisper =
    previous?.whisper_words ??
    reportWords(result ?? {}).map(({ text, start, end, probability, joins_previous }) => ({
      text,
      start,
      end,
      ...(typeof probability === 'number' && probability >= 0 && probability <= 1
        ? { probability }
        : {}),
      ...(joins_previous ? { joins_previous: true } : {}),
    }));
  if (!whisper.length && !words.every(hinted)) invalid('This recording has no transcript to edit.');
  for (const word of words)
    if (!word.text || /[\p{White_Space}\u001c-\u001f]/u.test(word.text))
      invalid('each word must be non-empty text without spaces');
  const written = writtenWords(whisper);
  const timed: Edit['words'] = [];
  let from = 0,
    typed = 0;
  for (const { i, j, length } of matches(...diffKeys(written, words))) {
    if (j > typed) {
      const run = words.slice(typed, j);
      if (i > from) spread(timed, run, written[from].start, written[i - 1].end);
      else insert(timed, run, written[i - 1], written[i]);
    }
    for (let k = i; k < i + length; k++) {
      written[k].parts.forEach(({ text, start, end }, index) =>
        timed.push({
          text: text.trim(),
          start,
          end,
          changed: false,
          ...(index ? { joins_previous: true } : {}),
        })
      );
    }
    from = i + length;
    typed = j + length;
  }
  return {
    schema: 1,
    edited_at: new Date().toISOString(),
    whisper_words: whisper,
    words: timed,
    consumed_by: previous?.consumed_by ?? null,
  };
}
