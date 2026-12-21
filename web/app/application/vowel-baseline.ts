import type { ReadingVowels, VowelBaseline, Vowels } from './generated';

type Triple = Vowels[string];
type Take = { id: string; timestamp: string };
export type ReadingContext = Take & { history: (Take & { reading: ReadingVowels })[] };

const mean = (values: number[]) => values.reduce((a, b) => a + b, 0) / values.length;
const shift = (row: Triple, base: Triple) => mean(row.map((v, i) => Math.log(v / base[i])));
const change = (value: number, variation: number) =>
  Math.abs(value) > Math.max(0.015, variation) + 1e-12 ? 100 * Math.expm1(value) : null;

function valid(row: Triple) {
  return (
    Array.isArray(row) &&
    row.length === 3 &&
    row.every(Number.isFinite) &&
    0 < row[0] &&
    row[0] < row[1] &&
    row[1] < row[2]
  );
}

function compare(current: Vowels, refs: Vowels[]): VowelBaseline {
  const matched: VowelBaseline['matched'] = [];
  const shifts: number[] = [];
  for (const label of Object.keys(current).sort()) {
    const current_hz = current[label];
    const rows = refs.map((ref) => ref[label]);
    if (!valid(current_hz) || !rows.every(valid)) continue;
    const median = (i: number) => rows.map((row) => row[i]).sort((a, b) => a - b)[1];
    const baseline_hz: Triple = [median(0), median(1), median(2)];
    const variation_log = Math.max(...rows.map((row) => Math.abs(shift(row, baseline_hz))));
    const value = shift(current_hz, baseline_hz);
    shifts.push(value);
    matched.push({
      label,
      baseline_hz,
      current_hz,
      variation_log,
      shift_percent: change(value, variation_log),
    });
  }
  if (!matched.length) return { status: 'no_match', count: 3, matched };
  const mean_log_shift = mean(shifts);
  const spread = Math.max(
    ...refs.map((ref) =>
      Math.abs(mean(matched.map((row) => shift(ref[row.label], row.baseline_hz))))
    )
  );
  return {
    status: 'comparison',
    count: 3,
    matched,
    mean_log_shift,
    shift_percent: change(mean_log_shift, 3 * spread),
  };
}

function labels(reading: ReadingVowels) {
  const vowels = reading?.vowels;
  return vowels && typeof vowels === 'object' && !Array.isArray(vowels)
    ? Object.values(vowels).filter(valid).length
    : 0;
}

function eligible(reading: ReadingVowels) {
  const count = labels(reading);
  return (
    count >= 3 && Number.isInteger(reading.token_count) && reading.token_count >= Math.max(5, count)
  );
}

function method(reading: ReadingVowels) {
  const versions = reading.method_versions;
  if (
    !['formants', 'reading_vowels', 'ctc_wav2vec2'].every(
      (k) => typeof versions?.[k] === 'string' && versions[k]
    ) ||
    reading.max_formant_hz === undefined ||
    typeof reading.optimize_formant_ceiling !== 'boolean' ||
    typeof reading.formant_mode !== 'string'
  )
    return null;
  return JSON.stringify([
    reading.max_formant_hz,
    reading.optimize_formant_ceiling,
    reading.formant_mode,
    versions.formants,
    versions.reading_vowels,
    versions.ctc_wav2vec2,
  ]);
}

// Match the installed selection order, even when restores arrive out of order.
export function vowelBaseline(
  reading: ReadingVowels,
  context: ReadingContext,
  goal: string,
  start?: number | null
): VowelBaseline {
  const status = (status: VowelBaseline['status'], count = 0): VowelBaseline => ({
    status,
    count,
    matched: [],
  });
  const now = Date.parse(context.timestamp) / 1000;
  if (!Number.isFinite(now) || typeof reading?.goal_profile !== 'string')
    return status('unavailable');
  const available = labels(reading);
  const current = method(reading);
  let incompatible = false;
  if (!start) return status(available ? 'set_goal' : 'unavailable');
  if (now < start || reading?.goal_profile !== goal) return status('outside_goal');
  const refs = context.history
    .filter((row) => {
      if (typeof row?.timestamp !== 'string' || typeof row.id !== 'string') return false;
      const time = Date.parse(row.timestamp) / 1000;
      if (
        !(time >= start && (time < now || (time === now && row.id < context.id))) ||
        row.reading?.goal_profile !== goal ||
        (row.reading.passage_id ?? null) !== (reading.passage_id ?? null) ||
        !eligible(row.reading)
      )
        return false;
      if (!current || method(row.reading) !== current) {
        incompatible = true;
        return false;
      }
      return true;
    })
    .sort((a, b) => Date.parse(a.timestamp) - Date.parse(b.timestamp) || (a.id < b.id ? -1 : 1))
    .slice(0, 3);
  if (!available) return status('unavailable', refs.length);
  if (!current) return status('incompatible');
  if (refs.length < 3) {
    if (!eligible(reading)) return status('sparse', refs.length);
    if (incompatible) return status('incompatible', refs.length + 1);
    return status(refs.length === 2 ? 'baseline' : 'building', refs.length + 1);
  }
  return compare(
    reading.vowels,
    refs.map((row) => row.reading.vowels)
  );
}
