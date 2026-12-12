import { el } from './shared/dom-helpers';
import { dateTimeLabel } from './recordings-format';
import type { MetricDetail } from './benchmark-data';

const METRIC_LABELS: Record<string, string> = {
  'pitch.mean': 'Pitch Mean (Hz)',
  'pitch.median': 'Pitch Median (Hz)',
  'pitch.min': 'Lowest voiced pitch (Hz)',
  'pitch.max': 'Highest voiced pitch (Hz)',
  'pitch.std_dev': 'Pitch Std Dev (Hz)',
  'pitch.std_dev_semitones': 'Pitch Std Dev (semitones)',
  'pitch.range': 'Pitch range (Hz, P5–P95 since method 2)',
  'pitch.percentage_voiced': 'Voiced %',
  'formants.f1_median': 'F1 Median (Hz)',
  'formants.f2_median': 'F2 Median (Hz)',
  'formants.f3_median': 'F3 Median (Hz)',
  'formants.f4_median': 'F4 Median (Hz)',
  'formants.formant_ceiling_hz': 'Formant Ceiling (Hz)',
  'formants.formant_dispersion_hz': 'Formant Dispersion (Hz)',
  'formants.vtl_cm': 'Apparent tract length (cm)',
  'formants.per_vowel.aggregate.f1_median': 'Per-Vowel F1 Median (Hz)',
  'formants.per_vowel.aggregate.f2_median': 'Per-Vowel F2 Median (Hz)',
  'formants.per_vowel.aggregate.f3_median': 'Per-Vowel F3 Median (Hz)',
  'harmonicity.mean_hnr_db': 'HNR Mean (dB)',
  'intensity.mean_db': 'Intensity Mean (dB)',
  'voice_quality.raw_h1_h2_db': 'H1-H2 Raw (dB)',
  'voice_quality.corrected_h1_h2_db': 'H1-H2 Corrected (dB)',
  'voice_quality.h1_a3_db': 'H1-A3 (dB)',
  'voice_quality.cpps_db': 'CPPS (dB)',
  'voice_quality.jitter_local_percent': 'Local Jitter (%)',
  'voice_quality.shimmer_local_percent': 'Local Shimmer (%)',
};

export function metricLabel(key: string) {
  return METRIC_LABELS[key] || key;
}

export function formatTimestamp(ts?: string) {
  if (!ts) return '';
  return dateTimeLabel(ts) ?? ts.substring(0, 19);
}

export function entryLabel(entryId?: string) {
  if (!entryId) return '';
  return entryId.replace(/^control-/, 'Control: ').replace(/-/g, ' ');
}

export function shortBranch(branch?: string) {
  if (!branch) return '';
  return branch.replace(/^(feat|fix|chore|docs|test)\//, '');
}

export function metricCell(detail?: MetricDetail | null) {
  const status = detail?.status;
  const metricClass =
    status === 'pass' || status === 'warn' || status === 'fail'
      ? 'bench-metric-' + status
      : undefined;
  if (detail?.value == null) {
    return el('td', { class: metricClass, text: '—' });
  }
  const val = detail.value.toFixed(1);
  if (!metricClass) {
    return el('td', { text: val });
  }
  const expected = detail.expected?.toFixed(1) ?? '?';
  const tolerance = detail.allowed != null ? ' (±' + detail.allowed.toFixed(1) + ')' : '';
  const offset =
    status !== 'pass' && detail.delta != null ? ', off by ' + detail.delta.toFixed(1) : '';
  return el('td', {
    children: [
      el('span', { class: metricClass, text: val }),
      el('span', {
        class: 'bench-metric-expected',
        text: 'expected ' + expected + tolerance + offset,
      }),
    ],
  });
}
